package nntp

import "sync/atomic"

var progressBlocks, progressArticles, progressErrors, progressRequests atomic.Uint64

// Progress contains counters, never subjects, credentials or message IDs.
func Progress() (blocks, articles, errors, requests uint64) {
 return progressBlocks.Load(), progressArticles.Load(), progressErrors.Load(), progressRequests.Load()
}
