package jmap

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"io"
	"net/http"
	"strings"
	"testing"
)

func mcTestBlobSession() *Session {
	cap := map[string]json.RawMessage{mcBlobCapability: json.RawMessage(`{}`)}
	return &Session{APIURL: "https://api.atomicmail.ai/jmap", DownloadURL: "https://api.atomicmail.ai/download/{blobId}", Capabilities: cap, Accounts: map[string]Account{"a": {AccountCapabilities: cap}}}
}
func TestMCAtomicBlobSelection(t *testing.T) {
	s := mcTestBlobSession()
	if !mcAtomicInlineBlob(s, "a") || mcAtomicInlineBlob(s, "b") || mcAtomicInlineBlob(nil, "a") {
		t.Fatal("account routing")
	}
	for _, url := range []string{"http://api.atomicmail.ai/jmap", "https://api.atomicmail.ai.example.com/jmap", "https://user@api.atomicmail.ai/jmap", "https://api.atomicmail.ai/jmap#fragment"} {
		s.APIURL = url
		if mcAtomicInlineBlob(s, "a") {
			t.Fatal("unexpected origin accepted")
		}
	}
	s = mcTestBlobSession()
	s.Accounts["a"] = Account{}
	if mcAtomicInlineBlob(s, "a") {
		t.Fatal("missing account capability accepted")
	}
	s = mcTestBlobSession()
	s.Capabilities = nil
	if mcAtomicInlineBlob(s, "a") {
		t.Fatal("missing server capability accepted")
	}
}
func TestMCAtomicBlobDecode(t *testing.T) {
	for _, tc := range []struct {
		body string
		ok   bool
	}{
		{`{"accountId":"a","list":[{"id":"b","size":3,"data:asBase64":"YWJj"}],"notFound":[]}`, true},
		{`{"accountId":"other","list":[{"id":"b","size":3,"data:asBase64":"YWJj"}]}`, false},
		{`{"accountId":"a","list":[{"id":"other","size":3,"data:asBase64":"YWJj"}]}`, false},
		{`{"accountId":"a","list":[{"id":"b","size":4,"data:asBase64":"YWJj"}]}`, false},
		{`{"accountId":"a","list":[{"id":"b","data:asBase64":"YWJj"}]}`, false},
		{`{"accountId":"a","list":[{"id":"b","size":3,"data:asBase64":"!!!!"}]}`, false},
		{`{"accountId":"a","list":[{"id":"b","size":3,"data:asBase64":[97,98,99]}]}`, false},
		{`{"accountId":"a","list":[{"id":"b","size":33554433,"data:asBase64":"YWJj"}]}`, false},
		{`{"accountId":"a","list":[],"notFound":["b"]}`, false},
		{`{"accountId":"a","list":[{"id":"b","size":3,"data:asBase64":"YWJj"}],"notFound":["b"]}`, false},
	} {
		r := &Responses{List: []Response{{Name: "Blob/get", CallID: "mc-blob", Args: json.RawMessage(tc.body)}}}
		data, err := mcDecodeAtomicBlob(r, "a", "b")
		if tc.ok {
			if err != nil || string(data) != "abc" {
				t.Fatal("valid response rejected")
			}
		} else if err == nil || data != nil {
			t.Fatal("invalid response accepted")
		}
	}
	for _, r := range []*Responses{nil, {}, {List: []Response{{Name: "error", CallID: "mc-blob"}}}, {List: []Response{{Name: "Blob/get", CallID: "wrong"}}}} {
		if data, err := mcDecodeAtomicBlob(r, "a", "b"); err == nil || data != nil {
			t.Fatal("invalid method accepted")
		}
	}
}

type mcBlobRoundTripper func(*http.Request) (*http.Response, error)

func (f mcBlobRoundTripper) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func TestMCAtomicBlobNativeDownload(t *testing.T) {
	mime := "Message-ID: <test@example.test>\r\n\r\nbody\x00\xff"
	s := mcTestBlobSession()
	calls := 0
	c := &Client{Auth: func(r *http.Request) { r.Header.Set("Authorization", "Bearer fixture") }, HTTP: &http.Client{Transport: mcBlobRoundTripper(func(r *http.Request) (*http.Response, error) {
		calls++
		if r.Header.Get("Authorization") != "Bearer fixture" {
			t.Fatal("auth missing")
		}
		var body string
		if calls == 1 {
			if r.Method != "POST" || r.URL.String() != s.APIURL {
				t.Fatal("incorrect inline request")
			}
			var req struct {
				Using       []string            `json:"using"`
				MethodCalls [][]json.RawMessage `json:"methodCalls"`
			}
			if json.NewDecoder(r.Body).Decode(&req) != nil || len(req.MethodCalls) != 1 || len(req.MethodCalls[0]) != 3 || string(req.MethodCalls[0][0]) != `"Blob/get"` {
				t.Fatal("invalid method")
			}
			var args struct {
				Account    string   `json:"accountId"`
				IDs        []string `json:"ids"`
				Properties []string `json:"properties"`
			}
			if json.Unmarshal(req.MethodCalls[0][1], &args) != nil || args.Account != "a" || len(args.IDs) != 1 || args.IDs[0] != "b" || strings.Join(args.Properties, ",") != "data:asBase64,size" || !strings.Contains(strings.Join(req.Using, ","), mcBlobCapability) {
				t.Fatal("wrong arguments")
			}
			result := map[string]any{"methodResponses": [][]any{{"Blob/get", map[string]any{"accountId": "a", "list": []map[string]any{{"id": "b", "size": len(mime), "data:asBase64": base64.StdEncoding.EncodeToString([]byte(mime))}}, "notFound": []string{}}, "mc-blob"}}}
			b, _ := json.Marshal(result)
			body = string(b)
		} else {
			if r.Method != "GET" || r.URL.Host != "other.example.test" {
				t.Fatal("ordinary provider path changed")
			}
			body = mime
		}
		return &http.Response{StatusCode: 200, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(body)), Request: r}, nil
	})}}
	for _, sess := range []*Session{s, {APIURL: "https://other.example.test/jmap", DownloadURL: "https://other.example.test/{blobId}", Capabilities: s.Capabilities, Accounts: s.Accounts}} {
		r, err := c.DownloadBlob(context.Background(), sess, "a", "b", "", ContentTypeMessage)
		if err != nil {
			t.Fatal(err)
		}
		data, err := io.ReadAll(r)
		r.Close()
		if err != nil || string(data) != mime {
			t.Fatal("bytes changed")
		}
	}
	if calls != 2 {
		t.Fatal("unexpected HTTP traffic")
	}
}
