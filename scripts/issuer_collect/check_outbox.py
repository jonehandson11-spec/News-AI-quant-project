"""Verify the exact upload set. Empty is a valid no-op. No repo or token access."""
import sys
from pathlib import Path
from issuer_relay import load,sha,encode
def inspect(dest):
    if not dest.is_dir() or dest.is_symlink():raise ValueError('bad_destination')
    entries=list(dest.iterdir())
    if not entries:return 0
    if not (dest/'index.json').is_file():raise ValueError('orphaned_part')
    if any(p.is_symlink() or not p.is_file() for p in entries):raise ValueError('non_file')
    prior=load(dest.parent/'prior.json')
    current=load(dest/'index.json')
    if encode(current)!=(dest/'index.json').read_bytes():raise ValueError('noncanonical_index')
    before,after=prior['items'],current['items']
    for u,editions in before.items():
        for v,parts in editions.items():
            if after.get(u,{}).get(v)!=parts:raise ValueError('changed_history')
    keep={h for k,versions in after.items() for v,parts in versions.items() if v not in before.get(k,{}) for h in parts}
    if {p.name for p in entries}!={'index.json'}|{h+'.bin'for h in keep}:raise ValueError('invalid_upload_set')
    for h in keep:
        f=dest/(h+'.bin')
        if not 412<f.stat().st_size<=16_500_000 or sha(f.read_bytes())!=h:raise ValueError('payload_hash')
    return len(keep)
if __name__=='__main__':
    try:print('verified encrypted parts',inspect(Path(sys.argv[1])))
    except Exception as e:
        print('issuer relay rejected',type(e).__name__,file=sys.stderr)
        raise SystemExit(1)
