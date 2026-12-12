package jmap

// Atomic's proxy refuses Email/import. Build a structured Email/set create
// from the native outgoing MIME; never silently omit unsupported parts.
import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"mime/quotedprintable"
	"net/http"
	"net/mail"
	"net/textproto"
	"regexp"
	"strings"
	"unicode/utf8"
)

func AtomicStructuredSend(session *Session) bool {
	if session == nil {
		return false
	}
	req, err := http.NewRequest(http.MethodPost, session.APIURL, nil)
	return err == nil && mcAtomicTarget(req) && req.URL.Fragment == ""
}

var mcMessageID = regexp.MustCompile(`<([^<>\s]+)>`)

type mcAttachment struct {
	typ, name string
	data      []byte
}
type mcStructured struct {
	email       map[string]any
	attachments []mcAttachment
	text, html  []map[string]string
	values      map[string]map[string]string
}

func mcCreateError(reason string) error {
	return &SubmissionError{Step: "create", SetError: SetError{Type: "invalidProperties", Description: reason}}
}

func mcStructuredMIME(raw []byte, envelope Envelope, sent string) (*mcStructured, error) {
	if len(raw) == 0 || len(raw) > mcBlobMaxBytes || sent == "" {
		return nil, mcCreateError("atomic structured message size or Sent mailbox invalid")
	}
	m, err := mail.ReadMessage(bytes.NewReader(raw))
	if err != nil {
		return nil, mcCreateError("atomic invalid MIME message")
	}
	s := &mcStructured{email: map[string]any{"mailboxIds": map[string]bool{sent: true}, "keywords": map[string]bool{"$draft": true, "$seen": true}}, values: map[string]map[string]string{}}
	// Native sender identity was matched before calling this function. Also
	// verify the raw From and the envelope agree; never normalize a different From.
	allowed := map[string]bool{}
	for _, a := range envelope.RcptTo {
		allowed[strings.ToLower(a)] = true
	}
	if len(allowed) == 0 {
		return nil, mcCreateError("atomic missing recipients")
	}
	for _, field := range []string{"From", "To", "Cc", "Bcc", "Reply-To"} {
		if m.Header.Get(field) == "" {
			if field == "From" {
				return nil, mcCreateError("atomic missing From")
			}
			continue
		}
		addresses, e := m.Header.AddressList(field)
		if e != nil {
			return nil, mcCreateError("atomic invalid address header")
		}
		if field == "From" && (len(addresses) != 1 || !strings.EqualFold(addresses[0].Address, envelope.MailFrom)) {
			return nil, mcCreateError("atomic From/envelope mismatch")
		}
		list := []map[string]string{}
		for _, a := range addresses {
			if field != "From" && field != "Reply-To" && !allowed[strings.ToLower(a.Address)] {
				return nil, mcCreateError("atomic recipient/envelope mismatch")
			}
			entry := map[string]string{"email": a.Address}
			if a.Name != "" {
				entry["name"] = a.Name
			}
			list = append(list, entry)
		}
		key := strings.ToLower(field)
		if field == "Reply-To" {
			key = "replyTo"
		}
		s.email[key] = list
	}
	// Include Bcc recipients from the native envelope even if the MIME builder
	// deliberately omitted the Bcc header. JMAP submission removes it in transit.
	visible := map[string]bool{}
	for _, key := range []string{"to", "cc", "bcc"} {
		if list, ok := s.email[key].([]map[string]string); ok {
			for _, a := range list {
				visible[strings.ToLower(a["email"])] = true
			}
		}
	}
	bcc, _ := s.email["bcc"].([]map[string]string)
	for _, a := range envelope.RcptTo {
		if !visible[strings.ToLower(a)] {
			bcc = append(bcc, map[string]string{"email": a})
			visible[strings.ToLower(a)] = true
		}
	}
	if len(bcc) > 0 {
		s.email["bcc"] = bcc
	}
	subject, e := new(mime.WordDecoder).DecodeHeader(m.Header.Get("Subject"))
	if e != nil || !utf8.ValidString(subject) {
		return nil, mcCreateError("atomic unsupported subject encoding")
	}
	s.email["subject"] = subject
	for _, field := range []struct{ header, key string }{{"Message-ID", "messageId"}, {"In-Reply-To", "inReplyTo"}, {"References", "references"}} {
		value := strings.TrimSpace(m.Header.Get(field.header))
		if value == "" {
			if field.header == "Message-ID" {
				return nil, mcCreateError("atomic Message-ID required")
			}
			continue
		}
		ids := []string{}
		for _, match := range mcMessageID.FindAllStringSubmatch(value, -1) {
			ids = append(ids, match[1])
		}
		if len(ids) == 0 || (field.header == "Message-ID" && len(ids) != 1) || strings.TrimSpace(mcMessageID.ReplaceAllString(value, "")) != "" {
			return nil, mcCreateError("atomic unsupported message identity header")
		}
		s.email[field.key] = ids
	}
	if date := m.Header.Get("Date"); date != "" {
		t, e := mail.ParseDate(date)
		if e != nil {
			return nil, mcCreateError("atomic invalid date")
		}
		s.email["sentAt"] = t.UTC().Format("2006-01-02T15:04:05Z")
	}
	if err := s.part(textproto.MIMEHeader(m.Header), m.Body, 0); err != nil {
		return nil, err
	}
	if len(s.text)+len(s.html) == 0 {
		return nil, mcCreateError("atomic message has no supported text body")
	}
	if len(s.text) > 0 {
		s.email["textBody"] = s.text
	}
	if len(s.html) > 0 {
		s.email["htmlBody"] = s.html
	}
	s.email["bodyValues"] = s.values
	return s, nil
}

func (s *mcStructured) part(h textproto.MIMEHeader, r io.Reader, depth int) error {
	if depth > 8 || len(s.text)+len(s.html)+len(s.attachments) > 64 {
		return mcCreateError("atomic MIME nesting or part limit")
	}
	typ, params, e := mime.ParseMediaType(h.Get("Content-Type"))
	if h.Get("Content-Type") == "" {
		typ = "text/plain"
		params = map[string]string{}
		e = nil
	}
	if e != nil {
		return mcCreateError("atomic invalid content type")
	}
	if strings.HasPrefix(typ, "multipart/") {
		if (typ != "multipart/mixed" && typ != "multipart/alternative") || params["boundary"] == "" {
			return mcCreateError("atomic unsupported multipart structure")
		}
		p := multipart.NewReader(r, params["boundary"])
		for {
			part, e := p.NextRawPart()
			if e == io.EOF {
				break
			}
			if e != nil {
				return mcCreateError("atomic invalid multipart body")
			}
			if e = s.part(part.Header, part, depth+1); e != nil {
				return e
			}
			part.Close()
		}
		return nil
	}
	switch strings.ToLower(strings.TrimSpace(h.Get("Content-Transfer-Encoding"))) {
	case "", "7bit", "8bit", "binary":
	case "base64":
		r = base64.NewDecoder(base64.StdEncoding, r)
	case "quoted-printable":
		r = quotedprintable.NewReader(r)
	default:
		return mcCreateError("atomic unsupported transfer encoding")
	}
	data, e := io.ReadAll(io.LimitReader(r, mcBlobMaxBytes+1))
	if e != nil || len(data) > mcBlobMaxBytes {
		return mcCreateError("atomic MIME part unreadable or too large")
	}
	disp, dp, e := mime.ParseMediaType(h.Get("Content-Disposition"))
	if h.Get("Content-Disposition") == "" {
		disp = ""
		dp = map[string]string{}
		e = nil
	}
	if e != nil {
		return mcCreateError("atomic invalid content disposition")
	}
	if h.Get("Content-ID") != "" || disp == "inline" && typ != "text/plain" && typ != "text/html" {
		return mcCreateError("atomic inline/related MIME not supported")
	}
	name := dp["filename"]
	if name == "" {
		name = params["name"]
	}
	if disp == "attachment" || name != "" {
		if name == "" || strings.HasPrefix(typ, "message/") {
			return mcCreateError("atomic unsupported attachment")
		}
		s.attachments = append(s.attachments, mcAttachment{typ, name, data})
		return nil
	}
	if typ != "text/plain" && typ != "text/html" {
		return mcCreateError("atomic unsupported body MIME type")
	}
	charset := strings.ToLower(params["charset"])
	if (charset != "" && charset != "utf-8" && charset != "us-ascii") || !utf8.Valid(data) {
		return mcCreateError("atomic unsupported body charset")
	}
	partID := fmt.Sprintf("p%d", len(s.values)+1)
	s.values[partID] = map[string]string{"value": string(data)}
	entry := map[string]string{"partId": partID, "type": typ}
	if typ == "text/plain" {
		if len(s.text) > 0 {
			return mcCreateError("atomic multiple plain bodies unsupported")
		}
		s.text = append(s.text, entry)
	} else {
		if len(s.html) > 0 {
			return mcCreateError("atomic multiple HTML bodies unsupported")
		}
		s.html = append(s.html, entry)
	}
	return nil
}

// Keep the native queue's safe refusal/ambiguous distinction. Never retry a
// request of uncertain outcome in this adapter. No remote mutation is made
// before parsing and validating the entire MIME message.
func (c *Client) SendAtomicStructured(ctx context.Context, session *Session, accountID string, out Outgoing, raw []byte) (*Sent, error) {
	if !AtomicStructuredSend(session) || c.Auth == nil || session.PrimaryAccount(CapabilityMail) != accountID || session.PrimaryAccount(CapabilitySubmission) != accountID || out.IdentityID == "" || out.SentID == "" {
		return nil, mcCreateError("atomic submission binding missing")
	}
	account, ok := session.Accounts[accountID]
	if !ok || account.IsReadOnly {
		return nil, mcCreateError("atomic submission account not writable")
	}
	for _, cap := range []string{CapabilityMail, CapabilitySubmission} {
		if _, ok := session.Capabilities[cap]; !ok {
			return nil, mcCreateError("atomic server capability missing")
		}
		if _, ok := account.AccountCapabilities[cap]; !ok {
			return nil, mcCreateError("atomic account capability missing")
		}
	}
	s, err := mcStructuredMIME(raw, out.Envelope, out.SentID)
	if err != nil {
		return nil, err
	}
	using := []string{CapabilityMail, CapabilitySubmission}
	calls := []Invocation{}
	if len(s.attachments) > 0 {
		// Atomic documents in-band uploads and creation-ID references in the
		// same batch. Standalone returned blob IDs need not resolve in Email/set
		// on this proxy. Reuse the existing per-file capability/size validation.
		parts := []map[string]string{}
		blobs := map[string]any{}
		for i, a := range s.attachments {
			args, e := mcAtomicUploadArgs(session, accountID, a.typ, a.data)
			if e != nil {
				return nil, &SubmissionError{Step: "upload", SetError: SetError{Type: "serverUnavailable", Description: e.Error()}}
			}
			key := fmt.Sprintf("b%d", i+1)
			blobs[key] = args["create"].(map[string]any)["mime"]
			parts = append(parts, map[string]string{"blobId": "#" + key, "type": a.typ, "name": a.name})
		}
		s.email["attachments"] = parts
		using = append(using, mcBlobCapability)
		calls = append(calls, Invocation{Name: "Blob/upload", Args: map[string]any{"accountId": accountID, "create": blobs}, CallID: "blobs"})
	}
	// Use provider-documented Sent mailbox creation and success keyword update.
	// The account's native identity was validated; Atomic infers the identity
	// from the verified From/envelope, as documented for this proxy.
	create := map[string]any{"accountId": accountID, "create": map[string]any{"draft": s.email}}
	submit := map[string]any{"accountId": accountID, "create": map[string]any{"send": map[string]any{"emailId": "#draft", "envelope": out.Envelope}}, "onSuccessUpdateEmail": map[string]any{"#send": map[string]any{"keywords/$draft": nil, "keywords/$sent": true}}}
	calls = append(calls, Invocation{Name: "Email/set", Args: create, CallID: "0"}, Invocation{Name: "EmailSubmission/set", Args: submit, CallID: "1"})
	res, err := c.Call(ctx, session, using, calls...)
	if err != nil {
		return nil, fmt.Errorf("atomic structured submission outcome uncertain: %w", err)
	}
	return mcAtomicSendResponse(res, accountID)
}

type mcSetOutcome struct {
	AccountID string `json:"accountId"`
	Created   map[string]struct {
		ID string `json:"id"`
	} `json:"created"`
	NotCreated map[string]SetError `json:"notCreated"`
}

func mcAtomicSendResponse(res *Responses, account string) (*Sent, error) {
	// Require both exact method responses; an inconclusive/partial answer is
	// ambiguous, not proof that no mail was sent.
	if res == nil {
		return nil, errors.New("atomic structured submission response missing")
	}
	var created, submitted mcSetOutcome
	var ce, se error
	var createCount, submitCount int
	for _, v := range res.List {
		switch v.CallID {
		case "0":
			if v.Name == "Email/set" {
				createCount++
				ce = json.Unmarshal(v.Args, &created)
			} else if v.Name == "error" {
				createCount++
				ce = res.Get("0", &created)
			}
		case "1":
			if v.Name == "EmailSubmission/set" {
				submitCount++
				se = json.Unmarshal(v.Args, &submitted)
			} else if v.Name == "error" {
				submitCount++
				se = res.Get("1", &submitted)
			}
		}
	}
	if createCount != 1 || submitCount != 1 {
		return nil, errors.New("atomic structured submission response incomplete or duplicate")
	}
	if ce == nil && se == nil && created.AccountID == account && submitted.AccountID == account && len(created.Created) == 1 && len(submitted.Created) == 1 && len(created.NotCreated) == 0 && len(submitted.NotCreated) == 0 && created.Created["draft"].ID != "" && submitted.Created["send"].ID != "" {
		return &Sent{EmailID: created.Created["draft"].ID, SubmissionID: submitted.Created["send"].ID}, nil
	}
	// Refusals before successful creation can safely be reported as not sent.
	// A created copy with a failed submit is intentionally ambiguous here: do
	// not accumulate drafts or resubmit without reconciliation.
	if submitted.Created["send"].ID == "" && created.Created["draft"].ID == "" {
		if ce != nil {
			e := refusedMethod("create", "Email/set", ce)
			var refusal *SubmissionError
			if errors.As(e, &refusal) {
				return nil, refusal
			}
		}
		if ce == nil && created.AccountID == account && len(created.Created) == 0 {
			if f, ok := created.NotCreated["draft"]; ok {
				return nil, &SubmissionError{Step: "create", SetError: f}
			}
		}
	}
	if se != nil {
		return nil, fmt.Errorf("atomic submission outcome unverified: %w", se)
	}
	if f, ok := submitted.NotCreated["send"]; ok {
		return nil, fmt.Errorf("atomic submission refused; retained created copy for reconciliation: %s", f.Error())
	}
	return nil, errors.New("atomic structured submission outcome unverified")
}
