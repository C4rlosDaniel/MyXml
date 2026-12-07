"""Etiquetas profissionais: atomicidade, jobs, filtros e permissões."""

from __future__ import annotations

import json
from types import SimpleNamespace
from datetime import datetime, timezone

import pytest
from fastapi import HTTPException

from app.config import settings
from app.routers import documents, tags
from app.services import tag_service
from app.workers import tag_job_worker


class FakeResponse:
    def __init__(self, data=None, count=None):
        self.data = data
        self.count = count


class FakeQuery:
    def __init__(self, store, table):
        self.store = store
        self.table = table
        self._op = 'select'
        self._payload = None
        self._eq = []
        self._gte = []
        self._lte = []
        self._ilike = []
        self._in = None
        self._order = None
        self._limit = None
        self._range = None
        self._count = False
        self._maybe_single = False
        self._rpc = None

    def select(self, *_a, **kw):
        self._count = bool(kw.get('count'))
        return self

    def eq(self, field, value):
        self._eq.append((field, str(value)))
        return self

    def gte(self, field, value):
        self._gte.append((field, str(value)))
        return self

    def lte(self, field, value):
        self._lte.append((field, str(value)))
        return self

    def ilike(self, field, value):
        self._ilike.append((field, str(value).strip('%').lower()))
        return self

    def in_(self, field, values):
        self._in = (field, {str(v) for v in values})
        return self

    def order(self, *a, **kw):
        self._order = a
        return self

    def limit(self, n):
        self._limit = int(n) if isinstance(n, (int, float)) else 50
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def insert(self, payload):
        self._op = 'insert'
        self._payload = payload
        return self

    def update(self, payload):
        self._op = 'update'
        self._payload = payload
        return self

    def delete(self):
        self._op = 'delete'
        return self

    def upsert(self, payload, **kw):
        self._op = 'upsert'
        self._payload = payload
        return self

    def maybe_single(self):
        self._maybe_single = True
        return self

    def _filtrar(self, rows):
        for field, valor in self._eq:
            rows = [r for r in rows if str(r.get(field)) == valor]
        for field, valor in self._gte:
            rows = [r for r in rows if str(r.get(field) or '') >= valor]
        for field, valor in self._lte:
            rows = [r for r in rows if str(r.get(field) or '') <= valor]
        for field, valor in self._ilike:
            rows = [r for r in rows if valor in str(r.get(field) or '').lower()]
        if self._in:
            field, valores = self._in
            rows = [r for r in rows if str(r.get(field)) in valores]
        return rows

    def execute(self):
        if self._rpc:
            return self._executar_rpc()
        linhas = self._filtrar(list(self.store.setdefault(self.table, [])))
        if self._order:
            campo = self._order[0]
            linhas.sort(key=lambda r: str(r.get(campo) or ''))
        if self._range:
            inicio, fim = self._range
            linhas = linhas[inicio:fim + 1]
        elif self._limit is not None:
            linhas = linhas[:self._limit]

        if self._op == 'select':
            dados = linhas
            if self._maybe_single:
                dados = linhas[0] if linhas else None
            return FakeResponse(dados, count=len(self.store.get(self.table, [])) if self._count else None)

        if self._op in {'insert', 'upsert'}:
            payloads = self._payload if isinstance(self._payload, list) else [self._payload]
            inseridos = []
            for payload in payloads:
                linha = dict(payload)
                linha.setdefault('id', f'{self.table}-{len(self.store[self.table]) + 1}')
                if self.table == 'document_tags' and any(
                    all(linha.get(k) == antigo.get(k) for k in ('company_id', 'document_type', 'document_key', 'tag_id'))
                    for antigo in self.store[self.table]
                ):
                    continue
                self.store[self.table].append(linha)
                inseridos.append(linha)
            return FakeResponse(inseridos)

        if self._op == 'update':
            atualizados = []
            for linha in self.store[self.table]:
                if all(str(linha.get(k)) == v for k, v in self._eq):
                    linha.update(self._payload)
                    atualizados.append(dict(linha))
            return FakeResponse(atualizados)

        if self._op == 'delete':
            eliminados = [l for l in linhas if all(str(l.get(k)) == v for k, v in self._eq)]
            self.store[self.table] = [l for l in self.store[self.table] if l not in eliminados]
            return FakeResponse(eliminados)
        return FakeResponse([])

    def _executar_rpc(self):
        nome, params = self._rpc
        assert nome == 'apply_document_tags'
        adicionados = removidos = 0
        for item in params['p_items']:
            for tag_id in params['p_add']:
                existe = any(
                    r['company_id'] == params['p_company_id']
                    and r['document_type'] == item['document_type']
                    and r['document_key'] == item['document_key']
                    and r['tag_id'] == tag_id
                    for r in self.store['document_tags']
                )
                if not existe:
                    self.store['document_tags'].append({
                        'company_id': params['p_company_id'],
                        'document_type': item['document_type'],
                        'document_key': item['document_key'],
                        'tag_id': tag_id,
                        'applied_by': params['p_actor'],
                    })
                    nomes = {str(r['id']): str(r.get('name') or '') for r in self.store['tags']}
                    self.store['document_tag_events'].append({
                        'company_id': params['p_company_id'], 'action': 'aplicada', 'tag_id': tag_id,
                        'tag_name': nomes.get(tag_id, ''), 'actor_user_id': params['p_actor'],
                    })
                    adicionados += 1
            for tag_id in params['p_remove']:
                antes = len(self.store['document_tags'])
                self.store['document_tags'] = [
                    r for r in self.store['document_tags']
                    if not (
                        r['company_id'] == params['p_company_id']
                        and r['document_type'] == item['document_type']
                        and r['document_key'] == item['document_key']
                        and r['tag_id'] == tag_id
                    )
                ]
                if len(self.store['document_tags']) < antes:
                    self.store['document_tag_events'].append({
                        'company_id': params['p_company_id'], 'action': 'removida', 'tag_id': tag_id,
                    })
                    removidos += 1
        return FakeResponse({'added': adicionados, 'removed': removidos, 'affected': adicionados + removidos})


class FakeClient:
    def __init__(self, store):
        self.store = store

    def from_(self, table):
        return FakeQuery(self.store, table)

    def rpc(self, name, params):
        q = FakeQuery(self.store, '_rpc')
        q._rpc = (name, params)
        return q


def _user(role='admin'):
    return {'id': 'u-1', 'role': role, 'email': 'x@y.z'}


def _store():
    return {
        'tags': [
            {'id': 't1', 'company_id': 'co-a', 'name': 'Bar', 'name_normalized': 'bar', 'color': '#EF4444', 'status': 'ativa', 'usage_count': 0},
            {'id': 't2', 'company_id': 'co-a', 'name': 'Loja', 'name_normalized': 'loja', 'color': None, 'status': 'inativa', 'usage_count': 0},
        ],
        'document_tags': [],
        'document_tag_events': [],
        'tag_jobs': [],
        'document_index': [
            {'company_id': 'co-a', 'document_type': 'nfce', 'document_key': '111', 'situacao': 'autorizada', 'emitida_em': '2026-01-01', 'search_text': 'alfa'},
            {'company_id': 'co-a', 'document_type': 'nfce', 'document_key': '222', 'situacao': 'autorizada', 'emitida_em': '2026-02-01', 'search_text': 'beta'},
        ],
        'notes': [
            {'id': 'n1', 'company_id': 'co-a', 'chave': '111', 'numero': '1', 'serie': '1', 'emitida_em': '2026-01-01', 'valor': 10, 'situacao': 'autorizada', 'client_name': 'x', 'storage_path': None},
            {'id': 'n2', 'company_id': 'co-a', 'chave': '222', 'numero': '2', 'serie': '1', 'emitida_em': '2026-02-01', 'valor': 20, 'situacao': 'autorizada', 'client_name': 'y', 'storage_path': None},
        ],
    }


@pytest.fixture
def client(monkeypatch):
    store = _store()
    fake = FakeClient(store)
    monkeypatch.setattr(documents, 'get_supabase_admin', lambda: fake)
    monkeypatch.setattr(tags, 'get_supabase_admin', lambda: fake)
    monkeypatch.setattr(tag_job_worker, 'get_supabase_admin', lambda: fake)
    monkeypatch.setattr(documents, '_guard', lambda: None)
    monkeypatch.setattr(tags, '_guard', lambda: None)
    monkeypatch.setattr(documents, 'allowed_company_ids', lambda user, client: None)
    monkeypatch.setattr(tags, 'allowed_company_ids', lambda user, client: None)
    return fake


def test_listagem_com_busca_status_e_contador(client):
    resp = tags.listar_tags(company_id='co-a', user=_user())
    assert [i['name'] for i in resp['items']] == ['Bar', 'Loja']
    assert all('usage_count' in i and i['status'] in {'ativa', 'inativa'} for i in resp['items'])

    so_ativas = tags.listar_tags(company_id='co-a', search='bar', status='ativa', user=_user())
    assert [i['name'] for i in so_ativas['items']] == ['Bar']


def test_permissao_de_gestao(client):
    with pytest.raises(HTTPException) as exc:
        tags.criar_tag({'company_id': 'co-a', 'name': 'Nova'}, user=_user('contador'))
    assert exc.value.status_code == 403


def test_nome_ate_30_caracteres(client):
    with pytest.raises(HTTPException) as exc:
        tags.criar_tag({'company_id': 'co-a', 'name': 'x' * 31}, user=_user())
    assert exc.value.status_code == 422


def test_aplicacao_unica_e_idempotente(client):
    payload = {
        'company_id': 'co-a',
        'tagIdsToAdd': ['t1'],
        'tagIdsToRemove': [],
        'documentIds': [
            {'document_type': 'nfce', 'document_key': '111'},
            {'document_type': 'nfce', 'document_key': '222'},
        ],
    }
    r1 = documents.aplicar_tags_em_lote(payload, user=_user())
    assert r1['added'] == 2 and r1['async'] is False
    r2 = documents.aplicar_tags_em_lote(payload, user=_user())
    assert r2['added'] == 0
    assert len(client.store['document_tag_events']) == 2  # sem auditoria duplicada
    assert all(r['applied_by'] == 'u-1' for r in client.store['document_tags'])


def test_remocao_pela_mesma_api(client):
    aplicar = {
        'company_id': 'co-a', 'tagIdsToAdd': ['t1'], 'tagIdsToRemove': [],
        'documentIds': [{'document_type': 'nfce', 'document_key': '111'}],
    }
    documents.aplicar_tags_em_lote(aplicar, user=_user())
    remover = {
        'company_id': 'co-a', 'tagIdsToAdd': [], 'tagIdsToRemove': ['t1'],
        'documentIds': [{'document_type': 'nfce', 'document_key': '111'}],
    }
    resp = documents.aplicar_tags_em_lote(remover, user=_user())
    assert resp['removed'] == 1
    assert client.store['document_tags'] == []


def test_filtro_gera_job_202_sem_enviar_ids(client):
    payload = {
        'company_id': 'co-a',
        'tagIdsToAdd': ['t1'], 'tagIdsToRemove': [],
        'filter': {'types': ['nfce'], 'q': 'alfa'},
        'excludeIds': [], 'total': 350,
    }
    resp = documents.aplicar_tags_em_lote(payload, user=_user())
    assert resp.status_code == 202
    corpo = json.loads(resp.body)
    assert corpo['jobId'] and corpo['total'] == 350 and corpo['async'] is True
    job = client.store['tag_jobs'][0]
    assert job['document_ids'] is None and job['filter']['q'] == 'alfa'


def test_worker_resolve_filtro_e_aplica_em_lote(client, monkeypatch):
    monkeypatch.setattr(tag_job_worker, 'settings', SimpleNamespace(mock_mode=False))
    payload = {
        'company_id': 'co-a', 'tagIdsToAdd': ['t1'], 'tagIdsToRemove': [],
        'filter': {'types': ['nfce'], 'q': 'alfa'}, 'excludeIds': [], 'total': 2,
    }
    resp = documents.aplicar_tags_em_lote(payload, user=_user())
    job_id = json.loads(resp.body)['jobId']
    client.store['tag_jobs'][0]['id'] = job_id

    concluidos = tag_job_worker.executar_lote()
    assert concluidos >= 1
    job = client.store['tag_jobs'][0]
    assert job['status'] == 'completed'
    assert job['processed'] == 1  # somente "alfa"
    assert [r['document_key'] for r in client.store['document_tags']] == ['111']


def test_filtro_sem_etiqueta(client):
    client.store['document_tags'].append({
        'company_id': 'co-a', 'document_type': 'nfce', 'document_key': '111', 'tag_id': 't1',
    })
    resp = documents.listar_documentos(company_id='co-a', type=['nfce'], untagged=True, user=_user())
    assert [i['chave'] for i in resp['items']] == ['222']


def test_eventos_aparecem_no_historico(client):
    documents.aplicar_tags_em_lote({
        'company_id': 'co-a', 'tagIdsToAdd': ['t1'], 'tagIdsToRemove': [],
        'documentIds': [{'document_type': 'nfce', 'document_key': '111'}],
    }, user=_user())
    eventos = tags.listar_eventos(company_id='co-a', user=_user())['items']
    assert len(eventos) == 1
    assert eventos[0]['action'] == 'aplicada'
    assert eventos[0]['tag_name'] == 'Bar'
    assert eventos[0]['actor_user_id'] == 'u-1'


def test_tag_inativa_nao_pode_ser_aplicada(client):
    with pytest.raises(HTTPException) as exc:
        documents.aplicar_tags_em_lote({
            'company_id': 'co-a', 'tagIdsToAdd': ['t2'], 'tagIdsToRemove': [],
            'documentIds': [{'document_type': 'nfce', 'document_key': '111'}],
        }, user=_user())
    assert exc.value.status_code == 404
