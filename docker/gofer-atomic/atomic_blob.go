package jmap

// Atomic's advertised in-band blob capability retrieves the same original
// bytes as DownloadBlob. Gofer's callers still own persistence and parsing.
import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"net/http"
)

const mcBlobCapability = "urn:ietf:params:jmap:blob"

// Bound decoded memory, leaving room for base64 and JSON inside the native
// client's 64 MiB response budget. No silent truncation is permitted.
const mcBlobMaxBytes = 32 << 20

func mcAtomicInlineBlob(session *Session, accountID string) bool {
	if session == nil || accountID == "" {
		return false
	}
	req, err := http.NewRequest(http.MethodPost, session.APIURL, nil)
	if err != nil || !mcAtomicTarget(req) || req.URL.Fragment != "" {
		return false
	}
	account, ok := session.Accounts[accountID]
	if !ok {
		return false
	}
	_, server := session.Capabilities[mcBlobCapability]
	_, local := account.AccountCapabilities[mcBlobCapability]
	return server && local
}

func mcDecodeAtomicBlob(responses *Responses, accountID, blobID string) ([]byte, error) {
	if responses == nil || accountID == "" || blobID == "" || len(responses.List) != 1 {
		return nil, errors.New("jmap: atomic blob response missing")
	}
	response := responses.List[0]
	if response.Name != "Blob/get" || response.CallID != "mc-blob" {
		return nil, errors.New("jmap: atomic blob method failed")
	}
	var result struct {
		AccountID string   `json:"accountId"`
		NotFound  []string `json:"notFound"`
		List      []struct {
			ID   string `json:"id"`
			Size *int64 `json:"size"`
			Data string `json:"data:asBase64"`
		} `json:"list"`
	}
	if json.Unmarshal(response.Args, &result) != nil || result.AccountID != accountID || len(result.List) != 1 || len(result.NotFound) != 0 {
		return nil, errors.New("jmap: atomic blob account or response mismatch")
	}
	entry := result.List[0]
	if entry.ID != blobID || entry.Size == nil || *entry.Size <= 0 || *entry.Size > mcBlobMaxBytes {
		return nil, errors.New("jmap: atomic blob identity or size mismatch")
	}
	if len(entry.Data) != base64.StdEncoding.EncodedLen(int(*entry.Size)) {
		return nil, errors.New("jmap: atomic blob encoded size mismatch")
	}
	data, err := base64.StdEncoding.Strict().DecodeString(entry.Data)
	if err != nil || int64(len(data)) != *entry.Size {
		return nil, errors.New("jmap: atomic blob invalid base64 or size")
	}
	return data, nil
}

func (c *Client) mcDownloadAtomicBlob(ctx context.Context, session *Session, accountID, blobID string) (io.ReadCloser, error) {
	if !mcAtomicInlineBlob(session, accountID) || blobID == "" || c.Auth == nil {
		return nil, errors.New("jmap: atomic blob request refused")
	}
	res, err := c.Call(ctx, session, []string{mcBlobCapability}, Invocation{
		Name: "Blob/get", CallID: "mc-blob", Args: map[string]any{
			"accountId": accountID, "ids": []string{blobID},
			"properties": []string{"data:asBase64", "size"},
		},
	})
	if err != nil {
		return nil, err
	}
	data, err := mcDecodeAtomicBlob(res, accountID, blobID)
	if err != nil {
		return nil, err
	}
	return io.NopCloser(bytes.NewReader(data)), nil
}
