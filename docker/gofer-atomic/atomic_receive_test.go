package mail

import (
	"github.com/cristianadrielbraun/gofer/internal/models"
	"github.com/cristianadrielbraun/gofer/internal/providers"
	"testing"
	"time"
)

func TestMCAtomicReceiveScopeAndInterval(t *testing.T) {
	for _, tc := range []struct {
		provider, auth, endpoint string
		want                     bool
	}{
		{providers.ProviderJMAP, "plain", "https://api.atomicmail.ai/.well-known/jmap", true},
		{providers.ProviderJMAP, "plain", "https://api.atomicmail.ai:443/.well-known/jmap", true},
		{providers.ProviderJMAP, "plain", "https://api.atomicmail.ai.evil.test/.well-known/jmap", false},
		{providers.ProviderJMAP, "plain", "https://user@api.atomicmail.ai/.well-known/jmap", false},
		{providers.ProviderJMAP, "plain", "https://api.atomicmail.ai/.well-known/jmap?bad=1", false},
		{providers.ProviderJMAP, "plain", "http://api.atomicmail.ai/.well-known/jmap", false},
		{providers.ProviderIMAP, "plain", "https://api.atomicmail.ai/.well-known/jmap", false},
		{providers.ProviderJMAP, "oauth2", "https://api.atomicmail.ai/.well-known/jmap", false},
	} {
		cfg := &models.AccountConfig{Provider: tc.provider, AuthMethod: tc.auth, JMAPSessionURL: tc.endpoint}
		if got := mcAtomicManagedConfig(cfg); got != tc.want {
			t.Errorf("scope %q: %v", tc.endpoint, got)
		}
		want := 5 * time.Minute
		if tc.want {
			want = 30 * time.Second
		}
		if got := mcAtomicReceivePoll(cfg, 5*time.Minute); got != want {
			t.Errorf("interval: %v, want %v", got, want)
		}
		if got := mcAtomicReceivePoll(cfg, 10*time.Second); got != 10*time.Second {
			t.Error("shorter existing interval was increased")
		}
	}
	if mcAtomicManagedConfig(nil) {
		t.Fatal("nil account accepted")
	}
}
