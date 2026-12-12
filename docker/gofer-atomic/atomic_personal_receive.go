package mail

import (
	"context"
	"log"
	"time"

	"github.com/cristianadrielbraun/gofer/internal/models"
	"github.com/cristianadrielbraun/gofer/internal/providers"
)

// Personal/shared mode has its own account worker. Register the existing
// handler's native body hydration function; do not create another store.
func (o *SyncOrchestrator) SetMCAtomicPersonalHydrator(fn func(context.Context, string, int64) bool) {
	o.mu.Lock()
	defer o.mu.Unlock()
	o.mcAtomicPersonalHydrator = fn
}

func (o *SyncOrchestrator) mcAtomicPersonalReceive(ctx context.Context, accountID string) {
	if o.imapScope != nil || o.accountStore == nil || ctx.Err() != nil {
		return
	}
	cfg, err := o.accountStore.GetConfig(ctx, accountID)
	if err != nil || !mcAtomicManagedConfig(cfg) {
		return
	}
	log.Printf("jmap atomic personal receive %s: policy=active poll_seconds=30", accountID)
	// The native worker owns this loop and cancels it on stop/reconfiguration.
	// The normal scheduled sync retains its original interval for other accounts.
	var cursor int64
	for ctx.Err() == nil {
		cfg, err = o.accountStore.GetConfig(ctx, accountID)
		if err == nil && !mcAtomicManagedConfig(cfg) {
			return
		}
		if err == nil && o.db.IsEmailSyncEnabled(ctx, accountID) {
			// Use the existing account-sync gate so scheduled/manual syncs cannot
			// run at the same time. A busy account is retried at the next tick.
			cycle, cancel := context.WithTimeout(ctx, 2*time.Minute)
			run, finish, ok := o.beginAccountSync(cycle, accountID, accountSyncBackground)
			if ok {
				syncAccount := o.syncAccount
				if o.syncAccountOverride != nil {
					syncAccount = o.syncAccountOverride
				}
				err = syncAccount(run, accountID, true)
				if err != nil {
					if run.Err() == nil {
						o.markAccountSyncError(run, accountID, err)
					}
					log.Printf("jmap atomic personal receive %s: cycle=sync-error", accountID)
				} else {
					o.clearAccountSyncError(run, accountID)
					log.Printf("jmap atomic personal receive %s: cycle=sync-ok", accountID)
					cursor = o.mcAtomicPersonalHydrate(run, accountID, cursor)
				}
				finish()
			} else {
				log.Printf("jmap atomic personal receive %s: cycle=busy", accountID)
			}
			cancel()
		} else if err != nil {
			log.Printf("jmap atomic personal receive %s: cycle=configuration-error", accountID)
		}
		timer := time.NewTimer(mcAtomicReceiveInterval)
		select {
		case <-ctx.Done():
			timer.Stop()
			return
		case <-timer.C:
		}
	}
}

// Only ordinary password-authenticated IMAP accounts enter the RFC worker.
// Native IDLE and scheduled synchronization remain authoritative for headers.
func mcRFCPersonalConfig(cfg *models.AccountConfig) bool {
	return cfg != nil && cfg.Provider == providers.ProviderIMAP && cfg.AuthMethod == "plain"
}

func (o *SyncOrchestrator) mcRFCPersonalReceive(ctx context.Context, accountID string) {
	if o.imapScope != nil || o.accountStore == nil || ctx.Err() != nil {
		return
	}
	cfg, err := o.accountStore.GetConfig(ctx, accountID)
	if err != nil || !mcRFCPersonalConfig(cfg) {
		return
	}
	log.Printf("imap rfc personal hydration %s: policy=active poll_seconds=30", accountID)
	var cursor int64
	for ctx.Err() == nil {
		cfg, err = o.accountStore.GetConfig(ctx, accountID)
		if err == nil && !mcRFCPersonalConfig(cfg) {
			return
		}
		if err == nil && o.db.IsEmailSyncEnabled(ctx, accountID) {
			// Use the native gate to avoid racing header reconciliation. Do
			// not request a second sync, alter IDLE, or fetch via the UI.
			cycle, cancel := context.WithTimeout(ctx, mcAtomicHydrateBudget)
			run, finish, ok := o.beginAccountSync(cycle, accountID, accountSyncBackground)
			if ok {
				cursor = o.mcPersonalHydrate(run, accountID, cursor, "imap rfc")
				finish()
			}
			cancel()
		}
		timer := time.NewTimer(mcAtomicReceiveInterval)
		select {
		case <-ctx.Done():
			timer.Stop()
			return
		case <-timer.C:
		}
	}
}

func (o *SyncOrchestrator) mcAtomicPersonalHydrate(ctx context.Context, accountID string, cursor int64) int64 {
	return o.mcPersonalHydrate(ctx, accountID, cursor, "jmap atomic")
}

func (o *SyncOrchestrator) mcPersonalHydrate(ctx context.Context, accountID string, cursor int64, lane string) int64 {
	ctx, cancel := context.WithTimeout(ctx, mcAtomicHydrateBudget)
	defer cancel()
	o.mu.Lock()
	hydrate := o.mcAtomicPersonalHydrator
	o.mu.Unlock()
	if hydrate == nil {
		log.Printf("%s personal receive %s: cycle=hydrator-unavailable", lane, accountID)
		return cursor
	}
	rows, err := o.db.Read().QueryContext(ctx, mcAtomicMissingOriginalsSQL, accountID, cursor, cursor, mcAtomicHydrateBatch)
	if err != nil {
		log.Printf("%s hydration %s: local candidate lookup failed", lane, accountID)
		return cursor
	}
	var ids []int64
	for rows.Next() {
		var id int64
		if err = rows.Scan(&id); err != nil {
			break
		}
		ids = append(ids, id)
	}
	if err == nil {
		err = rows.Err()
	}
	rows.Close() // Never hold a DB reader while fetching or committing MIME.
	if err != nil {
		return cursor
	}
	attempted, saved := 0, 0
	for _, id := range ids {
		if ctx.Err() != nil || !o.db.IsEmailSyncEnabled(ctx, accountID) {
			break
		}
		cursor = id
		attempted++
		attempt, stop := context.WithTimeout(ctx, 30*time.Second)
		if hydrate(attempt, accountID, id) {
			saved++
		}
		stop()
	}
	log.Printf("%s hydration %s: attempted=%d persisted=%d deferred=%d", lane, accountID, attempted, saved, attempted-saved)
	if attempted == len(ids) && len(ids) < mcAtomicHydrateBatch {
		return 0
	}
	return cursor
}
