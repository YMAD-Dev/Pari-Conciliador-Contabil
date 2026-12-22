"""Fase 0: fontes disponíveis, ordem explícita e conclusão separada da cobertura."""
import json

SOURCE_KINDS={'accounting','repository','fiscal','financial'}
PHASES=[('Levantamento de fontes',None),('Mapeamento e inventário','inventory'),
        ('Padrões e escrituração existente','patterns'),('Extratos e normalização','normalization'),
        ('Comparação e classificação','engine'),('Consolidação e controles de liberação','validation'),
        ('Entrega e publicação','report')]


class SourceSurvey:
    def __init__(self,flow):self.flow=flow;self.db=flow.db

    def enabled(self,run):return json.loads(run['request_json']).get('process_version')==2

    def order(self,node):
        if node['kind']=='accounting':return 0
        if node['kind']=='fiscal':return 5
        if node['kind']=='financial':return 6
        row=self.db.execute('SELECT provider FROM document_repositories WHERE id=?',(node['source_id'],)).fetchone()
        provider=row[0] if row else ''
        if provider=='microsoft365':
            service=self.db.execute('SELECT service FROM document_repository_services WHERE repository_id=?',(node['source_id'],)).fetchone()
            provider=service[0] if service else 'onedrive'
        return {'google-drive-desktop':1,'onedrive':2,'onedrive-desktop':2,'sharepoint':3,'sharepoint-desktop':3}.get(provider,4)

    def sources(self,run,nodes=None):
        available={(kind,source) for kind,_,source in self.flow._source_definitions(run)}
        return sorted((n for n in (nodes or self.flow.nodes(run['id'])) if (n['kind'],n['source_id']) in available),key=lambda n:(self.order(n),n['id']))

    def done(self,run,node):
        if node['state'] in {'succeeded','skipped'}:return True
        if node['kind']=='repository':
            search=self.flow.discovery._get(node['id'])
            return bool(search and search['state']=='absent' and self.flow.discovery._absence_current(run,search))
        return False

    def complete(self,run,nodes=None):
        nodes=nodes or self.flow.nodes(run['id'])
        return any(n['kind']=='scope' and n['state']=='succeeded' for n in nodes) and all(self.done(run,n) for n in self.sources(run,nodes))

    def snapshot(self,run,nodes):
        ordered=self.sources(run,nodes);completed=sum(self.done(run,n) for n in ordered)
        mode=json.loads(run['request_json']).get('survey_mode','sequential')
        items=[{'id':n['id'],'name':n['label'],'kind':n['kind'],'order':i+1,'complete':self.done(run,n),'state':n['state']} for i,n in enumerate(ordered)]
        phases=[]
        for i,(title,kind) in enumerate(PHASES):
            step=next((n for n in nodes if n['kind']==kind),None)
            phases.append({'number':i,'title':title,'state':('succeeded' if self.complete(run,nodes) else 'running' if run['state']=='running' else 'needs_attention') if i==0 else step['state'] if step else 'not_started','node_id':step['id'] if step else None})
        return {'mode':mode,'completed':completed,'total':len(items),'percent':round(100*completed/len(items)) if items else 0,
                'complete':self.complete(run,nodes),'sources':items,'phases':phases,'version':2 if self.enabled(run) else 1}
