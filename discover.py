"""OSM objects -> review candidates. Never verifies endpoints or routes."""
import argparse,json,math,xml.etree.ElementTree as ET
from pathlib import Path
def save(path,obj): Path(path).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def distance(a,b):
    return math.hypot((a[0]-b[0])*111200,(a[1]-b[1])*111200*math.cos(math.radians((a[0]+b[0])/2)))
def tags(e):return {t.attrib['k']:t.attrib['v'] for t in e.findall('tag')}
def name(t):return ' '.join(t.get(k,'') for k in ('name','name:ja','name:en','alt_name','destination','destination:ref','ref')).strip()
def match(t,aliases):return any(a.casefold() in name(t).casefold() for a in aliases)
def read_objects(path):
    nodes={};features=[]
    it=ET.iterparse(path,events=('start','end'));_,root=next(it)
    for event,e in it:
        if event!='end' or e.tag not in ('node','way','relation'):continue
        t=tags(e);kind=e.tag;i=int(e.attrib['id']);xy=None;nds=[]
        if kind=='node':
            xy=[float(e.attrib['lat']),float(e.attrib['lon'])];nodes[i]=xy
        elif kind=='way':
            nds=[int(n.attrib['ref']) for n in e.findall('nd')];ll=[nodes[n] for n in nds if n in nodes]
            if ll:xy=[sum(x[j] for x in ll)/len(ll) for j in (0,1)]
        if xy and t and (name(t) or t.get('amenity')=='parking' or t.get('highway') in ('motorway_link','motorway_junction') or t.get('aerialway')=='station'):
            record=dict(osmType=kind,osmId=i,lat=xy[0],lon=xy[1],tags=t,source=f'https://www.openstreetmap.org/{kind}/{i}',verified=False,coordinateKind='node' if kind=='node' else 'way-node-average-not-road-point')
            if kind=='way' and t.get('highway')=='motorway_link' and len(nds)>=2:
                record['mappedWayEnds']=[{'nodeId':n,'lat':nodes[n][0],'lon':nodes[n][1],'source':f'https://www.openstreetmap.org/node/{n}','verified':False} for n in (nds[0],nds[-1]) if n in nodes]
            features.append(record)
        root.clear()
    return features
def near(features,anchors,radius,limit):
    if not anchors:return []
    result=[]
    for f in features:
        d=min(distance([f['lat'],f['lon']],a) for a in anchors)
        if d<=radius:result.append(dict(f,approxDistanceToSearchAnchorM=round(d)))
    return sorted(result,key=lambda f:f['approxDistanceToSearchAnchorM'])[:limit]
def discover(features,seeds):
    origins={};resorts={}
    junctions=[f for f in features if f['tags'].get('highway') in ('motorway_junction','motorway_link')]
    parks=[f for f in features if f['tags'].get('amenity')=='parking' or f['tags'].get('aerialway')=='station' or f['tags'].get('parking')=='surface']
    named=[f for f in features if name(f['tags'])]
    for k,aliases in seeds['origins'].items():
        matches=[f for f in junctions if match(f['tags'],aliases)][:30]
        anchors=[[f['lat'],f['lon']] for f in matches]
        origins[k]={'nameMatches':matches,'nearbyRampOrJunction':near(junctions,anchors,1500,40),'review':'Confirm on-ramp and outbound bearing; never use way average as road point.'}
    for s in seeds['resorts']:
        matches=[f for f in named if match(f['tags'],s['aliases'])][:50]
        anchors=[[f['lat'],f['lon']] for f in matches]+[[f['lat'],f['lon']] for f in s['areaHints']]
        resorts[str(s['id'])]={'name':s['name'],'nameMatches':matches,'nearbyParkingOrStation':near(parks,anchors,2000,50),'review':'Locate entrance on public motor road; station or parking center is not a verified road point.'}
    return {'license':'ODbL-1.0','credit':'© OpenStreetMap contributors','status':'reviewRequired','origins':origins,'resorts':resorts}
def main():
    p=argparse.ArgumentParser();p.add_argument('xml');p.add_argument('seeds');p.add_argument('output');a=p.parse_args()
    save(a.output,discover(read_objects(a.xml),json.loads(Path(a.seeds).read_text())))
if __name__=='__main__':main()
