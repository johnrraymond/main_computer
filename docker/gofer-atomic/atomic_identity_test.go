package jmap

import (
	"encoding/json"
	"testing"
)

func mcIdentityFixture() (*Session, *GetResponse[Identity]) {
	caps := map[string]json.RawMessage{CapabilityMail: json.RawMessage(`{}`), CapabilitySubmission: json.RawMessage(`{}`)}
	s := &Session{APIURL: "https://api.atomicmail.ai/jmap", Capabilities: caps,
		PrimaryAccounts: map[string]string{CapabilityMail: "mailbox1", CapabilitySubmission: "mailbox1"},
		Accounts:        map[string]Account{"mailbox1": {AccountCapabilities: caps}}}
	r := &GetResponse[Identity]{AccountID: "mailbox1", List: []Identity{{ID: "server-identity"}}}
	return s, r
}

func TestMCAtomicIdentityBound(t *testing.T) {
	s, r := mcIdentityFixture()
	mcRepairAtomicIdentity(s, "mailbox1", r)
	if r.List[0].Email != "mailbox1@atomicmail.ai" || r.List[0].ID != "server-identity" {
		t.Fatal("identity not repaired")
	}
	if _, ok := MatchIdentity(r.List, "mailbox1@atomicmail.ai"); !ok {
		t.Fatal("own sender rejected")
	}
	for _, addr := range []string{"mailbox2@atomicmail.ai", "mailbox1@example.com", "*@atomicmail.ai"} {
		if _, ok := MatchIdentity(r.List, addr); ok {
			t.Fatal("unbound sender accepted")
		}
	}
}

func TestMCAtomicIdentityRefusals(t *testing.T) {
	for _, c := range []struct {
		name   string
		change func(*Session, *GetResponse[Identity])
	}{
		{"foreign-host", func(s *Session, r *GetResponse[Identity]) { s.APIURL = "https://example.org/jmap" }},
		{"http", func(s *Session, r *GetResponse[Identity]) { s.APIURL = "http://api.atomicmail.ai/jmap" }},
		{"foreign-result", func(s *Session, r *GetResponse[Identity]) { r.AccountID = "mailbox2" }},
		{"foreign-primary", func(s *Session, r *GetResponse[Identity]) { s.PrimaryAccounts[CapabilitySubmission] = "mailbox2" }},
		{"no-capability", func(s *Session, r *GetResponse[Identity]) { delete(s.Capabilities, CapabilitySubmission) }},
		{"missing-id", func(s *Session, r *GetResponse[Identity]) { r.List[0].ID = "" }},
		{"ambiguous", func(s *Session, r *GetResponse[Identity]) { r.List = append(r.List, Identity{ID: "second"}) }},
		{"not-found", func(s *Session, r *GetResponse[Identity]) { r.NotFound = []string{"missing"} }},
		{"readonly", func(s *Session, r *GetResponse[Identity]) {
			a := s.Accounts["mailbox1"]
			a.IsReadOnly = true
			s.Accounts["mailbox1"] = a
		}},
	} {
		t.Run(c.name, func(t *testing.T) {
			s, r := mcIdentityFixture()
			c.change(s, r)
			mcRepairAtomicIdentity(s, "mailbox1", r)
			if r.List[0].Email != "" {
				t.Fatal("unexpected repair")
			}
		})
	}
}

func TestMCAtomicIdentityExplicitUnchanged(t *testing.T) {
	s, r := mcIdentityFixture()
	r.List[0].Email = "other@example.com"
	mcRepairAtomicIdentity(s, "mailbox1", r)
	if r.List[0].Email != "other@example.com" {
		t.Fatal("explicit identity changed")
	}
}
