# Execute the learning notebook without a Jupyter server (CI smoke check).
import json, os, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0,str(root))
path=root/'notebooks'/'Project_Context_and_Methods.ipynb'
nb=json.loads(path.read_text(encoding='utf-8'))
scope={'__name__':'__notebook__'}
for i,cell in enumerate(nb['cells'],1):
    if cell['cell_type']=='code':
        print(f'Running cell {i}',flush=True)
        exec(compile(''.join(cell['source']),f'{path.name}:{i}','exec'),scope)
print('Learning notebook executed successfully')
