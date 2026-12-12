package jmap

import (
	"context"
	"encoding/base64"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func mcAtomicTestJWT(exp int64) string {
	return "e30." + base64.RawURLEncoding.EncodeToString([]byte(fmt.Sprintf(`{"exp":%d}`, exp))) + ".sig"
}
func TestMCAtomicAuthBoundary(t *testing.T) {
	if _, ok := mcAtomicAuth("normal"); ok {
		t.Fatal("normal auth intercepted")
	}
	a, ok := mcAtomicAuth(mcAtomicPrefix + strings.Repeat("a", 64))
	if !ok {
		t.Fatal("marker")
	}
	for _, url := range []string{"http://api.atomicmail.ai/", "https://api.atomicmail.ai.evil.test/", "https://api.atomicmail.ai:444/", "https://user@api.atomicmail.ai/"} {
		r, _ := http.NewRequest("GET", url, nil)
		r.Header.Set("Authorization", "secret")
		a(r)
		if r.Header.Get("Authorization") != "" {
			t.Fatal("credential escaped")
		}
	}
}
func TestMCAtomicCache(t *testing.T) {
	d := t.TempDir()
	token := mcAtomicTestJWT(time.Now().Add(time.Minute).Unix())
	if err := os.WriteFile(filepath.Join(d, "capability.jwt"), []byte(token), 0600); err != nil {
		t.Fatal(err)
	}
	got, err := mcAtomicToken(context.Background(), d)
	if err != nil || got != token {
		t.Fatal("cache miss")
	}
	if mcAtomicJWT(mcAtomicTestJWT(time.Now().Unix()), time.Now()) {
		t.Fatal("expired accepted")
	}
	if _, err := mcAtomicToken(context.Background(), t.TempDir()); err == nil {
		t.Fatal("missing credential accepted")
	}
}
