package jmap

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

// Use the existing Atomic origin and advertised blob-capability guard. Upload
// is only allowed to a writable account. Native SendEmail still owns import,
// submission, and its ambiguous-outcome policy.
func mcAtomicUploadArgs(session *Session, accountID, contentType string, data []byte) (map[string]any, error) {
	if !mcAtomicInlineBlob(session, accountID) || session.Accounts[accountID].IsReadOnly {
		return nil, errors.New("jmap: atomic inline upload account refused")
	}
	if len(data) > mcBlobMaxBytes {
		return nil, fmt.Errorf("%w: atomic inline upload exceeds local bound", ErrUploadTooLarge)
	}
	var limits struct {
		MaxSizeBlobSet *int64 `json:"maxSizeBlobSet"`
		MaxDataSources *int64 `json:"maxDataSources"`
	}
	if err := json.Unmarshal(session.Accounts[accountID].AccountCapabilities[mcBlobCapability], &limits); err != nil {
		return nil, errors.New("jmap: atomic inline upload invalid account limits")
	}
	if limits.MaxSizeBlobSet != nil && (*limits.MaxSizeBlobSet < 0 || int64(len(data)) > *limits.MaxSizeBlobSet) {
		return nil, fmt.Errorf("%w: atomic inline upload exceeds account blob limit", ErrUploadTooLarge)
	}
	if limits.MaxDataSources != nil && *limits.MaxDataSources < 1 {
		return nil, errors.New("jmap: atomic inline upload data sources refused")
	}
	// Call enforces the full encoded request limit. Avoid allocating base64 for
	// a payload already too large even without the JSON envelope.
	if limit := session.Core.MaxSizeRequest; limit > 0 && int64(base64.StdEncoding.EncodedLen(len(data))) > limit {
		return nil, fmt.Errorf("%w: atomic inline upload exceeds request limit", ErrUploadTooLarge)
	}
	if limit := session.Core.MaxSizeUpload; limit > 0 && int64(len(data)) > limit {
		return nil, fmt.Errorf("%w: atomic inline upload exceeds server upload limit", ErrUploadTooLarge)
	}
	if contentType == "" {
		contentType = "application/octet-stream"
	}
	return map[string]any{"accountId": accountID, "create": map[string]any{"mime": map[string]any{
		"type": contentType, "data": []map[string]string{{"data:asBase64": base64.StdEncoding.EncodeToString(data)}},
	}}}, nil
}

func mcDecodeAtomicUpload(responses *Responses, accountID string, size int) (string, error) {
	if responses == nil || len(responses.List) != 1 || accountID == "" {
		return "", errors.New("jmap: atomic inline upload response missing")
	}
	response := responses.List[0]
	if response.CallID != "mc-upload" {
		return "", errors.New("jmap: atomic inline upload response call mismatch")
	}
	if response.Name == "error" {
		return "", errors.New("jmap: atomic inline upload method refused")
	}
	if response.Name != "Blob/upload" {
		return "", errors.New("jmap: atomic inline upload response method mismatch")
	}
	var result struct {
		AccountID string `json:"accountId"`
		Created   map[string]struct {
			ID   string `json:"id"`
			Size *int64 `json:"size"`
		} `json:"created"`
		NotCreated map[string]json.RawMessage `json:"notCreated"`
	}
	if json.Unmarshal(response.Args, &result) != nil || result.AccountID != accountID {
		return "", errors.New("jmap: atomic inline upload account or response mismatch")
	}
	if len(result.NotCreated) != 0 {
		return "", errors.New("jmap: atomic inline upload creation refused")
	}
	entry, ok := result.Created["mime"]
	if !ok || len(result.Created) != 1 || strings.TrimSpace(entry.ID) == "" || entry.Size == nil || *entry.Size != int64(size) {
		return "", errors.New("jmap: atomic inline upload blob identity or size mismatch")
	}
	return entry.ID, nil
}

func (c *Client) mcUploadAtomicBlob(ctx context.Context, session *Session, accountID, contentType string, data []byte) (string, error) {
	if c.Auth == nil {
		return "", errors.New("jmap: atomic inline upload authentication required")
	}
	args, err := mcAtomicUploadArgs(session, accountID, contentType, data)
	if err != nil {
		return "", err
	}
	res, err := c.Call(ctx, session, []string{mcBlobCapability}, Invocation{Name: "Blob/upload", CallID: "mc-upload", Args: args})
	if err != nil {
		return "", fmt.Errorf("jmap: atomic inline upload: %w", err)
	}
	return mcDecodeAtomicUpload(res, accountID, len(data))
}
