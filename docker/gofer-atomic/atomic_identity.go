package jmap

import (
	"net/http"
	"regexp"
	"strings"
)

// Atomic's authenticated primary account uses the mailbox local part as its
// account id. Some responses omit email on the sole sending identity. Repair
// only that representation; never introduce a wildcard or an extra identity.
var mcAtomicMailboxLocal = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{0,63}$`)

func mcRepairAtomicIdentity(session *Session, accountID string, result *GetResponse[Identity]) {
	if session == nil || result == nil || result.AccountID != accountID || len(result.List) != 1 || len(result.NotFound) != 0 {
		return
	}
	identity := &result.List[0]
	if identity.Email != "" || strings.TrimSpace(identity.ID) == "" || !mcAtomicMailboxLocal.MatchString(accountID) {
		return
	}
	req, err := http.NewRequest(http.MethodPost, session.APIURL, nil)
	if err != nil || !mcAtomicTarget(req) || req.URL.Fragment != "" {
		return
	}
	if session.PrimaryAccounts[CapabilityMail] != accountID || session.PrimaryAccounts[CapabilitySubmission] != accountID {
		return
	}
	account, ok := session.Accounts[accountID]
	if !ok || account.IsReadOnly {
		return
	}
	for _, capability := range []string{CapabilityMail, CapabilitySubmission} {
		if _, ok := session.Capabilities[capability]; !ok {
			return
		}
		if _, ok := account.AccountCapabilities[capability]; !ok {
			return
		}
	}
	identity.Email = accountID + "@atomicmail.ai"
}
