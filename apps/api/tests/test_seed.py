"""O seed --demo roda inteiro no banco de teste (pega regra nova que quebre os dados de exemplo)."""

import sys

from sqlalchemy import func, select

from app import seed
from app.models import Usuario, Venda


def test_seed_demo_roda_inteiro(monkeypatch):
    monkeypatch.setenv("DONO_NOME", "Dono (exemplo)")
    monkeypatch.setenv("DONO_EMAIL", "dono-seed@exemplo.com")
    monkeypatch.setenv("DONO_SENHA", "rcmotos123")
    monkeypatch.setattr(sys, "argv", ["app.seed", "--demo"])
    seed.main()
    with seed.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Venda)) >= 5
        assert db.scalar(select(Usuario).where(Usuario.email == "dono-seed@exemplo.com"))
