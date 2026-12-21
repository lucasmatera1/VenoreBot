"""Compare only identical source pixels; differences are not accuracy claims."""
import argparse
import json
from pathlib import Path

def compare(before,after):
    old={r['result']['frame_id']:r for r in before['rows']}
    new={r['result']['frame_id']:r for r in after['rows']}
    rows=[]
    for identity in sorted(old.keys() & new.keys()):
        a,b=old[identity],new[identity]
        changes={k:{'before':a['result'].get(k),'after':b['result'].get(k)}
                 for k in ('player','counts','direction','marks')
                 if a['result'].get(k)!=b['result'].get(k)}
        trials=lambda r:{(t['scale'],t['interpolation']):t['player_detected'] for t in r.get('synthetic_scale_checks',[])}
        x,y=trials(a),trials(b)
        rows.append({'frame_id':identity,'file':b['file'],'changes':changes,
            'synthetic_gains':[list(k) for k in sorted(x.keys() & y.keys()) if not x[k] and y[k]],
            'synthetic_losses':[list(k) for k in sorted(x.keys() & y.keys()) if x[k] and not y[k]]})
    return {'shared_frames':len(rows),'removed_frame_ids':sorted(old.keys()-new.keys()),
            'added_frame_ids':sorted(new.keys()-old.keys()),'accuracy_claim':False,'rows':rows}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before',type=Path);parser.add_argument('after',type=Path)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    result=compare(json.loads(args.before.read_text(encoding='utf8')),json.loads(args.after.read_text(encoding='utf8')))
    text=json.dumps(result,ensure_ascii=False,indent=2)
    if args.output:args.output.write_text(text,encoding='utf8')
    print(text)

if __name__=='__main__':main()
