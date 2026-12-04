from hashlib import sha256
import json
from pathlib import Path
from collections import Counter
import subprocess
import sys
from xml.etree import ElementTree
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import verify
verify.HERE=Path('sim/hv-variant/experiments/well-bias/physical').resolve()

out=Path('shuttle-results').resolve()
out.mkdir(exist_ok=True)
stream='/design/charge_pump_hv.gds'
options=['variant=gf180mcuD','decks=all,-antenna,-density,-cup','workers=1','threads=2']
base=['docker','run','--rm','--platform','linux/amd64','--workdir','/tmp','--entrypoint','nix',
      '-e','QT_QPA_PLATFORM=offscreen','-v',f'{verify.HERE}:/design:ro','-v',f'{out}:/results']
profile=[verify.IMAGE,'develop','--offline','/nix/var/nix/profiles/dev-profile','--command']
def inside(args, mounts=()):
    return subprocess.check_output([*base,*mounts,*profile,*args])
def checksum(p):
    return sha256(p.read_bytes()).hexdigest()
pdk=inside(['readlink','-f','/workspace/gf180mcu/gf180mcuD']).decode().strip()
assert '/90e033ba34bd5ee3091c8ea0d61c04c5f038fd74/' in pdk,pdk
version=inside(['klayout','-v']).decode().strip()
print(version,pdk,flush=True)
verify.native(out,'drc','drc/gf180mcu.drc',[f'input={stream}','report=/results/drc.lyrdb',*options])
verify.disconnect_vout(out/'vout-open.gds')
lvs=verify.compare(out,'lvs',stream)
opened=verify.compare(out,'vout-open','/results/vout-open.gds')
geometry=verify.ldmos_junctions(out/'lvs.spice', {'nfet_10v0_asym':8, 'pfet_10v0_asym':72})
correction=out/'klayout/drc/rule_decks'
correction.mkdir(parents=True,exist_ok=True)
hashes={};mounts=[]
for name in ('comp.rb','ldnmos.rb'):
    dest=correction/name
    path=f'{verify.TECH}/drc/rule_decks/{name}'
    dest.write_bytes(inside(['cat',path]))
    hashes[name]={'published':checksum(dest)}
    mounts+=['-v',f'{dest}:{path}:ro']
subprocess.run(['patch','-p1','-i',str(Path(__file__).with_name('foundry-55.diff'))],cwd=out,check=True)
for name in hashes:hashes[name]['corrected']=checksum(correction/name)
opts=[f'input={stream}','report=/results/corrected.lyrdb',*options]
(out/'corrected.log').write_bytes(inside(['klayout','-b','-r',f'{verify.TECH}/drc/gf180mcu.drc',*[v for a in opts for v in ('-rd',a)]],mounts))
def counts(p):
    return dict(sorted(Counter(i.findtext('category').strip("'") for i in ElementTree.parse(p).findall('./items/item')).items()))
doc={'gds_sha256':checksum(verify.HERE/'charge_pump_hv.gds'),'shuttle_image':verify.IMAGE,'shuttle_pdk':pdk.split('/')[-2],
     'engine':version,'native_lvs':lvs,'native_vout_open':opened,'native_ldmos_junctions':geometry,
     'published_rule_counts':counts(out/'drc.lyrdb'),'corrected_rule_counts':counts(out/'corrected.lyrdb'),
     'rule_file_sha256':hashes,'options':options,'foundry_correction':'65f63b4f7e4ce7081c82ca29ab4109849d704e7c'}
(out/'results.json').write_text(json.dumps(doc,indent=2)+'\n')
print(json.dumps(doc,indent=2))
assert lvs['status']=='match' and opened['status']=='mismatch' and geometry['status']=='match'
assert not doc['corrected_rule_counts'], doc

assert lvs['devices']=={'Match':783} and lvs['nets']=={'Match':80} and lvs['pins']=={'Match':5}
assert doc['published_rule_counts']=={'DF.13_MV':6,'MDN.17':6}
