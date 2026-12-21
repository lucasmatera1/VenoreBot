"""Evaluate annotated positions. A numerical pass is not representativeness."""
import argparse
import json
import math
from pathlib import Path
from diagnostics import process_file,build_info

ROOT=Path(__file__).resolve().parent

def evaluate(records,loader=process_file):
    seen={};rows=[];errors=[];duplicates=0
    correct=positive=negative=false_positive=0
    for entry in records:
        try:
            path=(ROOT/entry['file']).resolve()
            if not path.is_relative_to(ROOT):raise ValueError('Arquivo fora do projeto')
            if entry.get('origin')!='real-screenshot':raise ValueError('Amostra sintética excluída da meta real')
            if 'player' not in entry:raise ValueError('Anotação do jogador ausente')
            truth=entry['player']
            if truth is not None and (not isinstance(truth,list) or len(truth)!=2 or
                not all(isinstance(v,(int,float)) and math.isfinite(v) for v in truth)):
                raise ValueError('Posição de referência inválida')
            tolerance=float(entry.get('tolerance_px',12))
            if not math.isfinite(tolerance) or not 0<tolerance<=20:
                raise ValueError('Tolerância deve estar entre 0 e 20 pixels')
            observation=loader(path);result=observation.result()
            identity=result['frame_id']
            if identity in seen:
                if seen[identity]!=truth:raise ValueError('Anotações conflitantes para os mesmos pixels')
                duplicates+=1;continue
            seen[identity]=truth
            predicted=result['player'];distance=None
            if truth is None:
                negative+=1;false_positive+=predicted is not None
                passed=predicted is None
            else:
                h,w=result['shape'][:2]
                if not (0<=truth[0]<w and 0<=truth[1]<h):raise ValueError('Referência fora do campo')
                positive+=1
                if predicted is not None:distance=math.dist(truth,predicted)
                passed=distance is not None and distance<=tolerance
                correct+=passed
            rows.append({'file':entry['file'],'frame_id':identity,'expected':truth,
                         'predicted':predicted,'distance_px':distance,'correct':passed})
        except (ValueError,KeyError,OSError,TypeError) as exc:
            errors.append({'file':entry.get('file'),'error':str(exc)})
    rate=correct/positive if positive else None
    return {'unique_positive_frames':positive,'correct_player_positions':correct,
            'player_accuracy':rate,'unique_negative_frames':negative,'false_positives':false_positive,
            'duplicate_frames_excluded':duplicates,'errors':errors,'rows':rows,
            'numerical_target_met':positive>=100 and rate>=.95 and not errors,
            'representativeness_validated':False,'live_hunt_validated':False,
            'note':'Anotações são referências humanas. A meta numérica não comprova diversidade ou desempenho ao vivo.'}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',nargs='?',type=Path,default=ROOT/'annotations.json')
    args=parser.parse_args()
    records=json.loads(args.manifest.read_text(encoding='utf8'))['frames']
    result=evaluate(records);result['build']=build_info()
    out=ROOT/'reports';out.mkdir(exist_ok=True)
    (out/'dataset_evaluation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('rows','build')},ensure_ascii=False))

if __name__=='__main__':main()
