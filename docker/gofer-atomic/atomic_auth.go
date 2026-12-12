package jmap

// Main Computer Atomic Mail auth extension. Gofer's existing JMAP client and
// synchronization/storage paths remain authoritative. Only credentials change.
import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

const mcAtomicPrefix = "mc-atomic-jmap-v1:"
const mcAtomicRoot = "/data/mc-atomic-auth"

var mcAtomicSlot = regexp.MustCompile(`^[a-f0-9]{64}$`)
var mcAtomicLocks sync.Map
var mcAtomicHTTP = &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
var mcAtomicError = errors.New("atomic mail authentication unavailable")

func mcAtomicTarget(req *http.Request) bool {
	return req.URL.Scheme == "https" && (req.URL.Host == "api.atomicmail.ai" || req.URL.Host == "api.atomicmail.ai:443") && req.URL.User == nil
}

func mcAtomicJWT(raw string, now time.Time) bool {
	if len(raw) > 32768 {
		return false
	}
	parts := strings.Split(raw, ".")
	if len(parts) != 3 {
		return false
	}
	body, err := base64.RawURLEncoding.DecodeString(parts[1])
	if err != nil {
		return false
	}
	var claims struct {
		Exp int64 `json:"exp"`
	}
	return json.Unmarshal(body, &claims) == nil && claims.Exp > now.Add(25*time.Second).Unix()
}

func mcAtomicRead(dir, name string) string {
	raw, err := os.ReadFile(filepath.Join(dir, name))
	if err != nil || len(raw) > 32768 {
		return ""
	}
	return strings.TrimSpace(string(raw))
}

// Use a live session to mint a capability without running a CLI. The SDK is
// needed only when the session expires; never register a new account here.
func mcAtomicMint(ctx context.Context, session string) (string, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, "https://auth.atomicmail.ai/api/v1/capability", nil)
	if err != nil {
		return "", mcAtomicError
	}
	req.Header.Set("Authorization", "Bearer "+session)
	resp, err := mcAtomicHTTP.Do(req)
	if err != nil {
		return "", mcAtomicError
	}
	defer resp.Body.Close()
	if resp.StatusCode/100 != 2 {
		return "", mcAtomicError
	}
	scheme, token, ok := strings.Cut(resp.Header.Get("Authorization"), " ")
	if !ok || !strings.EqualFold(scheme, "Bearer") || !mcAtomicJWT(token, time.Now()) {
		return "", mcAtomicError
	}
	return token, nil
}

func mcAtomicSave(dir, name, value string) error {
	f, err := os.CreateTemp(dir, ".token-")
	if err != nil {
		return mcAtomicError
	}
	defer os.Remove(f.Name())
	if _, err = f.WriteString(value); err != nil {
		f.Close()
		return mcAtomicError
	}
	if f.Close() != nil {
		return mcAtomicError
	}
	return os.Rename(f.Name(), filepath.Join(dir, name))
}

func mcAtomicToken(ctx context.Context, dir string) (string, error) {
	v, _ := mcAtomicLocks.LoadOrStore(dir, make(chan struct{}, 1))
	lock := v.(chan struct{})
	select {
	case lock <- struct{}{}:
		defer func() { <-lock }()
	case <-ctx.Done():
		return "", mcAtomicError
	}
	if token := mcAtomicRead(dir, "capability.jwt"); mcAtomicJWT(token, time.Now()) {
		return token, nil
	}
	if session := mcAtomicRead(dir, "session.jwt"); mcAtomicJWT(session, time.Now()) {
		if token, err := mcAtomicMint(ctx, session); err == nil {
			if mcAtomicSave(dir, "capability.jwt", token) == nil {
				return token, nil
			}
		}
	}
	// A copied credentials file must exist before invoking the SDK. No signup.
	if info, err := os.Stat(filepath.Join(dir, "credentials.json")); err != nil || !info.Mode().IsRegular() {
		return "", mcAtomicError
	}
	// The local helper is installed at build time; no npx/package download in sync.
	cmd := exec.CommandContext(ctx, "/usr/local/bin/atomicmail", "jmap_request", "--ops-file", filepath.Join(dir, "probe.json"))
	cmd.Dir = dir
	for _, entry := range os.Environ() {
		if !strings.HasPrefix(entry, "ATOMIC_MAIL_") {
			cmd.Env = append(cmd.Env, entry)
		}
	}
	cmd.Env = append(cmd.Env, "ATOMIC_MAIL_CREDENTIALS_DIR="+dir, "ATOMIC_MAIL_AUTH_URL=https://auth.atomicmail.ai", "ATOMIC_MAIL_API_URL=https://api.atomicmail.ai")
	cmd.Stdout = io.Discard
	cmd.Stderr = io.Discard
	if cmd.Run() != nil {
		return "", mcAtomicError
	}
	if token := mcAtomicRead(dir, "capability.jwt"); mcAtomicJWT(token, time.Now()) {
		return token, nil
	}
	return "", mcAtomicError
}

// The upstream Auth callback cannot return an error. Never forward the local
// marker as a password; on refresh failure the provider refuses the request.
// Both BasicAuth and BearerAuth use this hook, for discovery and all subsequent
// operations. Ordinary JMAP accounts retain their original auth behavior.
func mcAtomicAuth(value string) (Auth, bool) {
	if !strings.HasPrefix(value, mcAtomicPrefix) {
		return nil, false
	}
	slot := strings.TrimPrefix(value, mcAtomicPrefix)
	return func(req *http.Request) {
		req.Header.Del("Authorization")
		if !mcAtomicSlot.MatchString(slot) || !mcAtomicTarget(req) {
			return
		}
		// The migration proof temporarily denies new authenticated Atomic
		// requests while verifying Gofer's persisted local originals.
		if _, err := os.Stat(filepath.Join(mcAtomicRoot, "proof-offline")); !os.IsNotExist(err) {
			return
		}
		token, err := mcAtomicToken(req.Context(), filepath.Join(mcAtomicRoot, slot))
		if err == nil {
			req.Header.Set("Authorization", "Bearer "+token)
		}
	}, true
}
