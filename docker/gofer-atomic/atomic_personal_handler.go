package handler

import (
	"context"
	"github.com/cristianadrielbraun/gofer/internal/mail/message"
)

// Called only by the scoped personal-mode account worker. Resolve ownership
// from native storage, never from an HTTP request or caller-supplied user ID.
func (h *Handler) mcAtomicPersonalHydrate(ctx context.Context, accountID string, msgID int64) bool {
	if ctx.Err() != nil || !h.db.IsEmailSyncEnabled(ctx, accountID) {
		return false
	}
	owner, err := h.db.GetAccountUserID(ctx, accountID)
	if err != nil || owner == "" {
		return false
	}
	info, err := h.db.GetMessageStorageInfoForUser(ctx, msgID, owner)
	if err != nil || info == nil || info.AccountID != accountID {
		return false
	}
	if info.RawPath == "" {
		// Reuse the native coalesced fetch/parse/store path. Its ordinary
		// fetched-body guard prevents duplicate attachment insertion.
		h.fetchAndStoreBody(message.WithDownloadLimit(ctx, message.AutoDownloadMaxBytes), msgID, accountID)
		info, err = h.db.GetMessageStorageInfoForUser(ctx, msgID, owner)
		if err != nil || info == nil || info.AccountID != accountID {
			return false
		}
	}
	if info.RawPath == "" {
		return false
	}
	raw, err := message.ReadSavedMessage(ctx, info.RawPath)
	return err == nil && len(raw) > 0
}
