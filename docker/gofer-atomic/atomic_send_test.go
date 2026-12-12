package jmap

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
)

const mcSendMIME = "From: Sender <a@atomicmail.ai>\r\nTo: b@atomicmail.ai\r\nSubject: hello\r\nMessage-ID: <test@atomicmail.ai>\r\nIn-Reply-To: <original@atomicmail.ai>\r\nReferences: <original@atomicmail.ai>\r\nContent-Type: text/plain; charset=UTF-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\nHello=20world\r\n"

func mcSendEnvelope() Envelope {
	return Envelope{MailFrom: "a@atomicmail.ai", RcptTo: []string{"b@atomicmail.ai", "hidden@atomicmail.ai"}}
}
func TestMCAtomicStructuredMIME(t *testing.T) {
	s, e := mcStructuredMIME([]byte(mcSendMIME), mcSendEnvelope(), "sent")
	if e != nil {
		t.Fatal(e)
	}
	if s.values["p1"]["value"] != "Hello world\r\n" || s.email["messageId"].([]string)[0] != "test@atomicmail.ai" || s.email["inReplyTo"].([]string)[0] != "original@atomicmail.ai" || s.email["bcc"].([]map[string]string)[0]["email"] != "hidden@atomicmail.ai" {
		t.Fatalf("message fields changed: %#v", s.email)
	}
	for _, raw := range []string{strings.Replace(mcSendMIME, "a@atomicmail.ai", "wrong@atomicmail.ai", 1), strings.Replace(mcSendMIME, "b@atomicmail.ai", "wrong@atomicmail.ai", 1), strings.Replace(mcSendMIME, "text/plain", "application/octet-stream", 1), strings.Replace(mcSendMIME, "UTF-8", "ISO-8859-2", 1)} {
		if _, e := mcStructuredMIME([]byte(raw), mcSendEnvelope(), "sent"); e == nil {
			t.Fatal("invalid message accepted")
		}
	}
}
func TestMCAtomicStructuredAttachment(t *testing.T) {
	raw := strings.Split(mcSendMIME, "Content-Type:")[0] + "Content-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\nContent-Type: text/plain\r\n\r\nhello\r\n--x\r\nContent-Type: application/octet-stream\r\nContent-Disposition: attachment; filename=a.bin\r\nContent-Transfer-Encoding: base64\r\n\r\nAAH/\r\n--x--\r\n"
	s, e := mcStructuredMIME([]byte(raw), mcSendEnvelope(), "sent")
	if e != nil || len(s.attachments) != 1 || string(s.attachments[0].data) != "\x00\x01\xff" || s.attachments[0].name != "a.bin" {
		t.Fatalf("attachment parse failed: %v", e)
	}
}
func TestMCAtomicStructuredResponse(t *testing.T) {
	a := Response{Name: "Email/set", CallID: "0", Args: json.RawMessage(`{"accountId":"a","created":{"draft":{"id":"email"}}}`)}
	b := Response{Name: "EmailSubmission/set", CallID: "1", Args: json.RawMessage(`{"accountId":"a","created":{"send":{"id":"submission"}}}`)}
	s, e := mcAtomicSendResponse(&Responses{List: []Response{a, b}}, "a")
	if e != nil || s.EmailID != "email" || s.SubmissionID != "submission" {
		t.Fatal("success not recognized", e)
	}
	for _, rows := range [][]Response{{a}, {b}, {a, {Name: b.Name, CallID: b.CallID, Args: json.RawMessage(`{"accountId":"wrong","created":{"send":{"id":"submission"}}}`)}}, {a, {Name: b.Name, CallID: b.CallID, Args: json.RawMessage(`{"accountId":"a","notCreated":{"send":{"type":"forbidden"}}}`)}}} {
		if s, e := mcAtomicSendResponse(&Responses{List: rows}, "a"); s != nil || e == nil {
			t.Fatal("ambiguous result accepted")
		}
	}
}
func TestMCAtomicStructuredNative(t *testing.T) {
	s := mcTestBlobSession()
	s.PrimaryAccounts = map[string]string{CapabilityMail: "a", CapabilitySubmission: "a"}
	s.Capabilities[CapabilityMail] = json.RawMessage(`{}`)
	s.Capabilities[CapabilitySubmission] = json.RawMessage(`{}`)
	a := s.Accounts["a"]
	a.AccountCapabilities[CapabilityMail] = json.RawMessage(`{}`)
	a.AccountCapabilities[CapabilitySubmission] = json.RawMessage(`{}`)
	s.Accounts["a"] = a
	calls := 0
	c := &Client{Auth: func(r *http.Request) { r.Header.Set("Authorization", "Bearer fixture") }, HTTP: &http.Client{Transport: mcBlobRoundTripper(func(r *http.Request) (*http.Response, error) {
		calls++
		var q struct {
			MethodCalls [][]json.RawMessage `json:"methodCalls"`
		}
		if json.NewDecoder(r.Body).Decode(&q) != nil || len(q.MethodCalls) != 2 || string(q.MethodCalls[0][0]) != `"Email/set"` || string(q.MethodCalls[1][0]) != `"EmailSubmission/set"` {
			t.Fatal("unexpected method")
		}
		var create map[string]any
		json.Unmarshal(q.MethodCalls[0][1], &create)
		draft := create["create"].(map[string]any)["draft"].(map[string]any)
		if draft["subject"] != "hello" || draft["messageId"].([]any)[0] != "test@atomicmail.ai" || r.Header.Get("Authorization") != "Bearer fixture" {
			t.Fatal("payload changed")
		}
		return &http.Response{StatusCode: 200, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(`{"methodResponses":[["Email/set",{"accountId":"a","created":{"draft":{"id":"email"}}},"0"],["EmailSubmission/set",{"accountId":"a","created":{"send":{"id":"submission"}}},"1"]]}`)), Request: r}, nil
	})}}
	sent, e := c.SendAtomicStructured(context.Background(), s, "a", Outgoing{IdentityID: "identity", SentID: "sent", Envelope: mcSendEnvelope()}, []byte(mcSendMIME))
	if e != nil || sent.EmailID != "email" || calls != 1 {
		t.Fatal("structured send failed", e)
	}
}

func TestMCAtomicStructuredAttachmentBatch(t *testing.T) {
	raw := strings.Split(mcSendMIME, "Content-Type:")[0] + "Content-Type: multipart/mixed; boundary=x\r\n\r\n--x\r\nContent-Type: text/plain\r\n\r\nhello\r\n--x\r\nContent-Type: application/octet-stream\r\nContent-Disposition: attachment; filename=a.bin\r\nContent-Transfer-Encoding: base64\r\n\r\nAAH/\r\n--x\r\nContent-Type: text/plain\r\nContent-Disposition: attachment; filename=b.txt\r\nContent-Transfer-Encoding: base64\r\n\r\nYWJj\r\n--x--\r\n"
	for _, refuse := range []bool{false, true} {
		s := mcTestBlobSession()
		s.PrimaryAccounts = map[string]string{CapabilityMail: "a", CapabilitySubmission: "a"}
		s.Capabilities[CapabilityMail] = json.RawMessage(`{}`)
		s.Capabilities[CapabilitySubmission] = json.RawMessage(`{}`)
		a := s.Accounts["a"]
		a.AccountCapabilities[CapabilityMail] = json.RawMessage(`{}`)
		a.AccountCapabilities[CapabilitySubmission] = json.RawMessage(`{}`)
		s.Accounts["a"] = a
		calls := 0
		c := &Client{Auth: func(r *http.Request) { r.Header.Set("Authorization", "Bearer fixture") }, HTTP: &http.Client{Transport: mcBlobRoundTripper(func(r *http.Request) (*http.Response, error) {
			calls++
			var q struct {
				Using       []string            `json:"using"`
				MethodCalls [][]json.RawMessage `json:"methodCalls"`
			}
			if json.NewDecoder(r.Body).Decode(&q) != nil || len(q.MethodCalls) != 3 || string(q.MethodCalls[0][0]) != `"Blob/upload"` || string(q.MethodCalls[1][0]) != `"Email/set"` || string(q.MethodCalls[2][0]) != `"EmailSubmission/set"` || !strings.Contains(strings.Join(q.Using, ","), mcBlobCapability) {
				t.Fatal("attachment methods not in one batch")
			}
			var upload struct {
				Account string `json:"accountId"`
				Create  map[string]struct {
					Type string              `json:"type"`
					Data []map[string]string `json:"data"`
				} `json:"create"`
			}
			if json.Unmarshal(q.MethodCalls[0][1], &upload) != nil || upload.Account != "a" || len(upload.Create) != 2 || string(q.MethodCalls[0][2]) != `"blobs"` {
				t.Fatal("wrong upload")
			}
			for key, expected := range map[string]string{"b1": "AAH/", "b2": "YWJj"} {
				e := upload.Create[key]
				if len(e.Data) != 1 || e.Data[0]["data:asBase64"] != expected {
					t.Fatal("attachment bytes changed")
				}
			}
			var create struct {
				Account string `json:"accountId"`
				Create  map[string]struct {
					Attachments []map[string]string `json:"attachments"`
				} `json:"create"`
			}
			if json.Unmarshal(q.MethodCalls[1][1], &create) != nil || create.Account != "a" {
				t.Fatal("wrong Email/set")
			}
			parts := create.Create["draft"].Attachments
			if len(parts) != 2 || parts[0]["blobId"] != "#b1" || parts[0]["name"] != "a.bin" || parts[0]["type"] != "application/octet-stream" || parts[1]["blobId"] != "#b2" || parts[1]["name"] != "b.txt" || parts[1]["type"] != "text/plain" {
				t.Fatal("creation references or metadata changed")
			}
			var submit struct {
				Create map[string]struct {
					Email string `json:"emailId"`
				} `json:"create"`
			}
			if json.Unmarshal(q.MethodCalls[2][1], &submit) != nil || submit.Create["send"].Email != "#draft" {
				t.Fatal("wrong submission reference")
			}
			body := `{"methodResponses":[["Blob/upload",{"accountId":"a","created":{"b1":{"id":"b-1","size":3},"b2":{"id":"b-2","size":3}}},"blobs"],["Email/set",{"accountId":"a","created":{"draft":{"id":"email"}}},"0"],["EmailSubmission/set",{"accountId":"a","created":{"send":{"id":"submission"}}},"1"]]}`
			if refuse {
				body = `{"methodResponses":[["Blob/upload",{"accountId":"a","notCreated":{"b1":{"type":"forbidden"}}},"blobs"],["Email/set",{"accountId":"a","notCreated":{"draft":{"type":"blobNotFound"}}},"0"],["EmailSubmission/set",{"accountId":"a","notCreated":{"send":{"type":"invalidProperties"}}},"1"]]}`
			}
			return &http.Response{StatusCode: 200, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(body)), Request: r}, nil
		})}}
		sent, e := c.SendAtomicStructured(context.Background(), s, "a", Outgoing{IdentityID: "identity", SentID: "sent", Envelope: mcSendEnvelope()}, []byte(raw))
		if calls != 1 {
			t.Fatal("attachments were sent in separate requests")
		}
		if refuse {
			if e == nil || sent != nil {
				t.Fatal("failed creation accepted")
			}
		} else if e != nil || sent == nil || sent.EmailID != "email" {
			t.Fatal("attachment submission failed", e)
		}
	}
}
