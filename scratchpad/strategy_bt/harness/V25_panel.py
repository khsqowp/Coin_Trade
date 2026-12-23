"""Build the one TRAIN-only panel for V25. Nothing on or after 2023-11-06 is kept."""
import os, pickle, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ROT_orderlevel as RO
import forward_score_rot as FSR

END = pd.Timestamp('2023-11-05')
out = Path(os.environ['TRADING_DATA_DIR']) / 'cache/v25_train'
out.mkdir(parents=True, exist_ok=True)
panel = dict(zip(('O', 'C', 'Q', 'F', 'FO'), FSR.load(END)))
keep = [s for s in panel['C'].columns if not RO.why_excluded(s)]
for k, v in panel.items():
    v = v.loc[v.index <= END]
    panel[k] = v[[c for c in keep if c in v.columns]] if getattr(v, 'ndim', 1) == 2 else v
    assert panel[k].index.max() <= END, k
    print(k, panel[k].shape, panel[k].index.min().date(), panel[k].index.max().date())
pickle.dump(panel, open(out / 'panel.pkl', 'wb'))
