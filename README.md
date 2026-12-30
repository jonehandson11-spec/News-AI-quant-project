# Live news archive · encrypted batch catalog

This branch is the append-only **catalog** of the existing encrypted live relay, independent of V4 and the rolling seven-day relay index. No article text or decrypted data is present here. The catalog points to immutable already-encrypted files by source commit and SHA-256; the commit ancestry also preserves access to prior relay objects.

The `live_rows` count is the original collector's batch observations, not a deduplicated document count. Any mixed historical envelope is explicitly excluded from the logical live partition; the one unclassified legacy envelope remains indexed but must not be used without verification. The referenced source files are already encrypted in the existing relay history; this branch neither publishes plaintext nor stores a second copy of the payloads. Storage/use are subject to the original source rights. A source tree path audit does not prove the ciphertext contents or prediction accuracy.

To inspect the archive use `catalog.json`. Only authorized project readers with the existing key may read the relevant live partition; do not share the key, reconstruct missing data, treat historical backfills as live, or overwrite the frozen V4. The cloud scoring/backtest chain remains separate.
