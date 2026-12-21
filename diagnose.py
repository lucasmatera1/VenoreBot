"""Offline report. Never imports or calls an input injector."""
from pathlib import Path
import json
import time
import cv2
from diagnostics import process_file,process_field,build_info

def main():
    root=Path(__file__).resolve().parent
    rows=[]
    for path in sorted((root/'capturas').glob('Campo_*.png')):
        start=time.perf_counter()
        observation=process_file(path)
        result=observation.result()
        trials=[]
        for scale in [.67,.8,1,1.25,1.5,2]:
            for name,interpolation in [('nearest',cv2.INTER_NEAREST),('linear',cv2.INTER_LINEAR)]:
                field=cv2.resize(observation.field,None,fx=scale,fy=scale,interpolation=interpolation)
                r=process_field(field).result()
                trials.append({'scale':scale,'interpolation':name,'player_detected':r['player'] is not None})
        rows.append({'file':path.name,'result':result,'processing_ms':observation.elapsed_ms,'synthetic_scale_checks':trials})
    report={'build':build_info(),'real_source_frames':len(rows),'representative_accuracy_validated':False,
            'live_hunt_validated':False,'rows':rows}
    out=root/'reports';out.mkdir(exist_ok=True)
    (out/'diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({'frames':len(rows),'scale_checks':sum(len(r['synthetic_scale_checks']) for r in rows),
                      'scale_player_found':sum(t['player_detected'] for r in rows for t in r['synthetic_scale_checks']),
                      'report':str(out/'diagnostic.json')}))

if __name__=='__main__':main()
