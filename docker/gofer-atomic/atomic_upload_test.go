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

func TestMCAtomicUploadDecode(t *testing.T) {
	for _, tc := range []struct {
		body string
		ok   bool
	}{
		{`{"accountId":"a","created":{"mime":{"id":"blob","size":3}}}`, true},
		{`{"accountId":"b","created":{"mime":{"id":"blob","size":3}}}`, false},
		{`{"accountId":"a","created":{"wrong":{"id":"blob","size":3}}}`, false},
		{`{"accountId":"a","created":{"mime":{"id":"blob","size":2}}}`, false},
		{`{"accountId":"a","created":{"mime":{"id":"blob"}}}`, false},
		{`{"accountId":"a","created":{"mime":{"id":"","size":3}}}`, false},
		{`{"accountId":"a","notCreated":{"mime":{"type":"invalidArguments"}}}`, false},
		{`{"accountId":"a","created":{"mime":{"id":"blob","size":3}},"notCreated":{"mime":{"type":"forbidden"}}}`, false},
	} {
		r := &Responses{List: []Response{{Name: "Blob/upload", CallID: "mc-upload", Args: json.RawMessage(tc.body)}}}
		id, err := mcDecodeAtomicUpload(r, "a", 3)
		if tc.ok {
			if err != nil || id != "blob" {
				t.Fatalf("valid creation rejected: %v", err)
			}
		} else if err == nil || id != "" {
			t.Fatal("invalid creation accepted")
		}
	}
	for _, r := range []*Responses{nil, {}, {List: []Response{{Name: "error", CallID: "mc-upload"}}}, {List: []Response{{Name: "Blob/upload", CallID: "wrong"}}}} {
		if id, err := mcDecodeAtomicUpload(r, "a", 3); err == nil || id != "" {
			t.Fatal("invalid response accepted")
		}
	}
}

func TestMCAtomicUploadLimits(t *testing.T) {
	for _, raw := range []string{`{"maxSizeBlobSet":2}`, `{"maxDataSources":0}`, `{"maxSizeBlobSet":"bad"}`} {
		s := mcTestBlobSession()
		a := s.Accounts["a"]
		a.AccountCapabilities = map[string]json.RawMessage{mcBlobCapability: json.RawMessage(raw)}
		s.Accounts["a"] = a
		if _, err := mcAtomicUploadArgs(s, "a", ContentTypeMessage, []byte("abc")); err == nil {
			t.Fatal("invalid limits accepted")
		}
	}
	s := mcTestBlobSession()
	s.Core.MaxSizeRequest = 3
	if _, err := mcAtomicUploadArgs(s, "a", ContentTypeMessage, []byte("abc")); err == nil {
		t.Fatal("request limit ignored")
	}
	s = mcTestBlobSession()
	a := s.Accounts["a"]
	a.IsReadOnly = true
	s.Accounts["a"] = a
	if _, err := mcAtomicUploadArgs(s, "a", ContentTypeMessage, []byte("abc")); err == nil {
		t.Fatal("read-only account accepted")
	}
	s = mcTestBlobSession()
	if _, err := mcAtomicUploadArgs(s, "other", ContentTypeMessage, []byte("abc")); err == nil {
		t.Fatal("wrong account accepted")
	}
}

func TestMCAtomicUploadNative(t *testing.T) {
	data := []byte("Message-ID: <fixture@example.test>\r\n\r\nbody\x00\xff")
	s := mcTestBlobSession()
	s.UploadURL = "https://api.atomicmail.ai/upload/{accountId}"
	calls := 0
	c := &Client{Auth: func(r *http.Request) { r.Header.Set("Authorization", "Bearer fixture") }, HTTP: &http.Client{Transport: mcBlobRoundTripper(func(r *http.Request) (*http.Response, error) {
		calls++
		if r.Method != "POST" || r.Header.Get("Authorization") != "Bearer fixture" {
			t.Fatal("wrong method or missing auth")
		}
		var body string
		if calls == 1 {
			if r.URL.String() != s.APIURL {
				t.Fatal("inline route not selected")
			}
			var request struct {
				Using       []string            `json:"using"`
				MethodCalls [][]json.RawMessage `json:"methodCalls"`
			}
			if json.NewDecoder(r.Body).Decode(&request) != nil || len(request.MethodCalls) != 1 || len(request.MethodCalls[0]) != 3 || string(request.MethodCalls[0][0]) != `"Blob/upload"` || string(request.MethodCalls[0][2]) != `"mc-upload"` || !strings.Contains(strings.Join(request.Using, ","), mcBlobCapability) {
				t.Fatal("wrong upload method")
			}
			var args struct {
				AccountID string `json:"accountId"`
				Create    map[string]struct {
					Data []map[string]string `json:"data"`
					Type string              `json:"type"`
				} `json:"create"`
			}
			if json.Unmarshal(request.MethodCalls[0][1], &args) != nil || args.AccountID != "a" || len(args.Create) != 1 {
				t.Fatal("wrong upload account or creation")
			}
			entry := args.Create["mime"]
			if entry.Type != ContentTypeMessage || len(entry.Data) != 1 || len(entry.Data[0]) != 1 || entry.Data[0]["data:asBase64"] != base64.StdEncoding.EncodeToString(data) {
				t.Fatal("MIME bytes changed")
			}
			b, _ := json.Marshal(map[string]any{"methodResponses": [][]any{{"Blob/upload", map[string]any{"accountId": "a", "created": map[string]any{"mime": map[string]any{"id": "inline-id", "size": len(data)}}}, "mc-upload"}}})
			body = string(b)
		} else {
			if r.URL.Host != "other.example.test" || r.Header.Get("Content-Type") != ContentTypeMessage {
				t.Fatal("normal HTTP upload changed")
			}
			b, _ := io.ReadAll(r.Body)
			if string(b) != string(data) {
				t.Fatal("HTTP MIME bytes changed")
			}
			body = `{"blobId":"http-id"}`
		}
		return &http.Response{StatusCode: 200, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(body)), Request: r}, nil
	})}}
	id, err := c.UploadBlob(context.Background(), s, "a", ContentTypeMessage, data)
	if err != nil || id != "inline-id" {
		t.Fatalf("inline upload failed: %v", err)
	}
	other := *s
	other.APIURL = "https://other.example.test/jmap"
	other.UploadURL = "https://other.example.test/upload/{accountId}"
	id, err = c.UploadBlob(context.Background(), &other, "a", ContentTypeMessage, data)
	if err != nil || id != "http-id" || calls != 2 {
		t.Fatalf("normal upload failed: %v", err)
	}
}
