# -*- coding: utf-8 -*-
"""Pertencimento de campanha/conjunto em lote (orcamento e status em lote).

Caso real: dono de todos os packs seleciona 23 campanhas do EI34 e aplica -50%.
6 mudam, 17 voltam "Não encontrado nos dados deste pack.". Causa: a checagem le a
tabela ads (uma linha por ANUNCIO) e o PostgREST corta a resposta em 1000 linhas
em silencio. Campanha cujos anuncios ficam depois da linha 1000 "nao existe".
"""
import unittest
from unittest import mock

from app.routes import facebook as FB

_CAP = 1000  # o que o PostgREST devolve no maximo, sem avisar


class _Resp:
    def __init__(self, data):
        self.data = data


class _AdsQuery:
    def __init__(self, rows):
        self._rows = rows
        self._owner = None
        self._col = None
        self._ids = set()
        self._ordered = False
        self._range = None

    def select(self, col, *a, **k):
        self._col = col
        return self

    def eq(self, col, val):
        if col == "user_id":
            self._owner = val
        return self

    def in_(self, col, vals):
        self._ids = set(vals)
        return self

    def order(self, *a, **k):
        self._ordered = True
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def execute(self):
        out = [
            {self._col: r[self._col]}
            for r in self._rows
            if r["user_id"] == self._owner and r[self._col] in self._ids
        ]
        if self._ordered:
            out.sort(key=lambda r: r[self._col])
        if self._range is not None:
            out = out[self._range[0] : self._range[1] + 1]
        return _Resp(out[:_CAP])


def _rows_ei34():
    """23 campanhas; as 6 primeiras com 170 anuncios (1020 linhas, ja passa de 1000),
    as outras 17 com 30 cada. Ordem de insercao = ordem fisica que o banco devolve."""
    rows = []
    for n in range(23):
        cid = f"C{n:02d}"
        qtd = 170 if n < 6 else 30
        for a in range(qtd):
            rows.append({"user_id": "igor", "campaign_id": cid, "adset_id": f"S{n:02d}", "ad_id": f"{cid}-A{a}"})
    rows.append({"user_id": "outro", "campaign_id": "C_ALHEIA", "adset_id": "S_ALHEIO", "ad_id": "X"})
    return rows


class TestFilterEntitiesPaginacao(unittest.TestCase):
    def _call(self, ids, entity_type="campaign", rows=None):
        rows = rows if rows is not None else _rows_ei34()
        sb = mock.Mock()
        sb.table.side_effect = lambda name: _AdsQuery(rows)
        with mock.patch.object(FB, "_sb_for", return_value=sb), \
             mock.patch.object(FB, "with_postgrest_retry", lambda _label, fn: fn()):
            return FB._filter_entities_belonging_to_user(
                user_jwt="jwt", user_id="igor", entity_type=entity_type, ids=list(ids)
            )

    def test_23_campanhas_com_mais_de_1000_anuncios_voltam_todas(self):
        ids = [f"C{n:02d}" for n in range(23)]
        self.assertEqual(self._call(ids), ids)

    def test_preserva_ordem_deduplica_e_barra_campanha_de_outro_usuario(self):
        ids = ["C22", "C_ALHEIA", "C00", "C22", "INEXISTENTE", "C05"]
        self.assertEqual(self._call(ids), ["C22", "C00", "C05"])

    def test_conjuntos_tambem_paginam(self):
        ids = [f"S{n:02d}" for n in range(23)]
        self.assertEqual(self._call(ids, entity_type="adset"), ids)

    def test_mais_de_200_ids_em_varios_lotes(self):
        rows = [
            {"user_id": "igor", "campaign_id": f"K{n:03d}", "adset_id": "s", "ad_id": f"K{n:03d}-{a}"}
            for n in range(450)
            for a in range(5)
        ]
        ids = [f"K{n:03d}" for n in range(450)]
        self.assertEqual(self._call(ids, rows=rows), ids)


if __name__ == "__main__":
    unittest.main()
