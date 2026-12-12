package mail

import (
	"context"
	"github.com/cristianadrielbraun/gofer/internal/config"
	"github.com/cristianadrielbraun/gofer/internal/models"
	"github.com/cristianadrielbraun/gofer/internal/providers"
	"testing"
	"time"
)

// Exercise the actual personal-mode account lifecycle against native storage,
// not the managed worker or a string-only hook test. No network calls.
func TestMCAtomicReceivePersonalWorker(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	db := newLabelSyncTestDB(t)
	if _, err := db.Write().ExecContext(ctx, `INSERT INTO accounts (id,user_id,provider,email_address,username,auth_method,jmap_session_url,email_sync_enabled) VALUES ('atomic-personal','default','jmap','fixture@atomicmail.ai','fixture@atomicmail.ai','plain','https://api.atomicmail.ai/.well-known/jmap',1)`); err != nil {
		t.Fatal(err)
	}
	accounts, err := config.NewAccountStore(db, []byte("0123456789abcdef0123456789abcdef"))
	if err != nil {
		t.Fatal(err)
	}
	o := NewSyncOrchestrator(db, accounts, nil, nil)
	calls := make(chan struct{}, 3)
	o.syncAccountOverride = func(_ context.Context, accountID string, _ bool) error {
		if accountID != "atomic-personal" {
			t.Error("unexpected account")
		}
		calls <- struct{}{}
		return nil
	}
	o.SetMCAtomicPersonalHydrator(func(context.Context, string, int64) bool {
		t.Error("empty inbox must not hydrate a message")
		return false
	})
	o.StartAccount(ctx, "atomic-personal")
	o.mu.Lock()
	worker := o.cancelFuncs["atomic-personal"]
	o.mu.Unlock()
	if worker == nil {
		t.Fatal("worker missing")
	}
	defer func() {
		cancel()
		select {
		case <-worker.done:
		case <-time.After(5 * time.Second):
			t.Error("worker did not stop")
		}
	}()
	for i := 0; i < 2; i++ {
		select {
		case <-calls:
		case <-time.After(5 * time.Second):
			t.Fatal("personal account loop did not execute")
		}
	}
	o.mu.Lock()
	group := o.idleWatchers["atomic-personal"]
	o.mu.Unlock()
	if group != nil {
		t.Fatal("Atomic SSE watcher started in personal mode")
	}
}

// Exercise the exact provider policy and the native worker's cancellation on
// an enrolled IMAP account. No remote network or extra header sync is needed.
func TestMCAtomicReceiveRFCPolicy(t *testing.T) {
	for _, tc := range []struct {
		cfg  *models.AccountConfig
		want bool
	}{
		{nil, false},
		{&models.AccountConfig{Provider: providers.ProviderIMAP, AuthMethod: "plain"}, true},
		{&models.AccountConfig{Provider: providers.ProviderIMAP, AuthMethod: "oauth2"}, false},
		{&models.AccountConfig{Provider: providers.ProviderJMAP, AuthMethod: "plain"}, false},
	} {
		if mcRFCPersonalConfig(tc.cfg) != tc.want {
			t.Fatal("unexpected RFC policy")
		}
	}
}

func TestMCAtomicReceiveRFCWorkerCancellation(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	db := newLabelSyncTestDB(t)
	if _, err := db.Write().ExecContext(ctx, `INSERT INTO accounts (id,user_id,provider,email_address,username,auth_method,email_sync_enabled) VALUES ('rfc-personal','default','imap','fixture@example.test','fixture@example.test','plain',1)`); err != nil {
		t.Fatal(err)
	}
	accounts, err := config.NewAccountStore(db, []byte("0123456789abcdef0123456789abcdef"))
	if err != nil {
		t.Fatal(err)
	}
	o := NewSyncOrchestrator(db, accounts, nil, nil)
	o.syncAccountOverride = func(context.Context, string, bool) error {
		t.Error("RFC hydration must not trigger header sync")
		return nil
	}
	o.SetMCAtomicPersonalHydrator(func(context.Context, string, int64) bool { t.Error("empty mailbox must not hydrate"); return false })
	done := make(chan struct{})
	go func() { defer close(done); o.mcRFCPersonalReceive(ctx, "rfc-personal") }()
	select {
	case <-done:
		t.Fatal("eligible RFC worker returned before cancellation")
	case <-time.After(100 * time.Millisecond):
	}
	cancel()
	select {
	case <-done:
	case <-time.After(5 * time.Second):
		t.Fatal("RFC worker did not stop")
	}
}
