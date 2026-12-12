package mail

import (
	"context"
	"log"
	"net/url"
	"time"

	"github.com/cristianadrielbraun/gofer/internal/models"
	"github.com/cristianadrielbraun/gofer/internal/providers"
	"github.com/cristianadrielbraun/gofer/internal/storage"
)

const mcAtomicReceiveInterval = 30 * time.Second
const mcAtomicHydrateBatch = 8
const mcAtomicHydrateBudget = 90 * time.Second

// Scope the policy to our enrolled Atomic account endpoint, not arbitrary JMAP.
func mcAtomicManagedConfig(cfg *models.AccountConfig) bool {
	if cfg == nil || cfg.Provider != providers.ProviderJMAP || cfg.AuthMethod != "plain" {
		return false
	}
	u, err := url.Parse(cfg.JMAPSessionURL)
	return err == nil && u.Scheme == "https" && (u.Host == "api.atomicmail.ai" || u.Host == "api.atomicmail.ai:443") && u.User == nil && u.Path == "/.well-known/jmap" && u.RawQuery == "" && u.Fragment == ""
}

func mcAtomicReceivePoll(cfg *models.AccountConfig, current time.Duration) time.Duration {
	if mcAtomicManagedConfig(cfg) && current > mcAtomicReceiveInterval {
		return mcAtomicReceiveInterval
	}
	return current
}

// The native account worker calls this only after successful header reconciliation
// and after releasing the account activity gate. No second store or UI request.
// The cursor is an in-memory fair scan hint, not a synchronization cursor. On
// restart an empty hint discovers missing originals directly from native storage.
func (s *UserIMAP) mcAtomicHydrate(ctx context.Context, owner, account string) {
	ctx, cancel := context.WithTimeout(ctx, mcAtomicHydrateBudget)
	defer cancel()
	s.mu.Lock()
	cursor := s.mcAtomicHydrateCursor[account]
	s.mu.Unlock()
	var ids []int64
	err := s.Routing().WithAccountForUser(ctx, owner, account, func(db *storage.DB) error {
		var enabled int
		if err := db.Read().QueryRowContext(ctx, `SELECT COALESCE(email_sync_enabled,1) FROM accounts WHERE id=?`, account).Scan(&enabled); err != nil || enabled != 1 {
			return err
		}
		rows, err := db.Read().QueryContext(ctx, mcAtomicMissingOriginalsSQL, account, cursor, cursor, mcAtomicHydrateBatch)
		if err != nil {
			return err
		}
		defer rows.Close()
		for rows.Next() {
			var id int64
			if err := rows.Scan(&id); err != nil {
				return err
			}
			ids = append(ids, id)
		}
		return rows.Err()
	})
	if err != nil {
		if ctx.Err() == nil {
			log.Printf("jmap atomic hydration %s: local candidate lookup failed", account)
		}
		return
	}
	var attempted, saved int
	var last int64
	for _, id := range ids {
		if ctx.Err() != nil {
			break
		}
		attempted++
		last = id
		// Use the native bounded download/parse/commit path, including its
		// message ownership, lifecycle, and provider identity checks.
		attemptCtx, stop := context.WithTimeout(ctx, 30*time.Second)
		_, err := s.ensureBody(attemptCtx, owner, id, bodyEnsureOriginal)
		stop()
		if err == nil {
			// A no-op or summary alone is not evidence of an original.
			var exists bool
			err = s.Routing().WithAccountForUser(ctx, owner, account, func(db *storage.DB) error {
				return db.Read().QueryRowContext(ctx, `SELECT EXISTS(SELECT 1 FROM messages WHERE account_id=? AND id=? AND COALESCE(raw_path,'')<>'')`, account, id).Scan(&exists)
			})
			if err == nil && exists {
				saved++
			}
		}
	}
	// Advance past failures, so an oversized or unavailable message cannot
	// permanently starve other messages. Wrap once the scan is exhausted.
	s.mu.Lock()
	if s.mcAtomicHydrateCursor == nil {
		s.mcAtomicHydrateCursor = make(map[string]int64)
	}
	if attempted == len(ids) && len(ids) < mcAtomicHydrateBatch {
		delete(s.mcAtomicHydrateCursor, account)
	} else if last != 0 {
		s.mcAtomicHydrateCursor[account] = last
	}
	s.mu.Unlock()
	if attempted > 0 {
		log.Printf("jmap atomic hydration %s: attempted=%d persisted=%d deferred=%d", account, attempted, saved, attempted-saved)
	}
}

const mcAtomicMissingOriginalsSQL = `SELECT id FROM messages WHERE account_id=? AND COALESCE(raw_path,'')='' AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?`
