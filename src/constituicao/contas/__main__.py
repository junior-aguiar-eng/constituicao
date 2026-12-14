"""CLI administrativa da camada de contas (`python -m constituicao.contas promover-owner`)."""

from __future__ import annotations

import argparse
import sys
import uuid
from typing import Any

from .modelos import RegistroAuditoriaAdmin, Usuario
from .repositorio import RepositorioContas


def _inicializar_firebase_padrao() -> tuple[Any, RepositorioContas]:
    import firebase_admin
    from firebase_admin import auth as fb_auth
    from firebase_admin import firestore as fb_firestore

    from .repositorio_firestore import RepositorioFirestore

    if not firebase_admin._apps:
        firebase_admin.initialize_app()
    client = fb_firestore.client()
    return fb_auth, RepositorioFirestore(client)


def promover_owner(
    email: str,
    *,
    motivo: str = 'Bootstrap administrativo via CLI',
    auth_mod: Any | None = None,
    repo: RepositorioContas | None = None,
) -> str:
    """Atribui Custom Claim `role=owner` no Firebase Auth e espelha em `usuarios/{uid}`."""
    email_norm = email.strip().lower()
    if not email_norm or '@' not in email_norm:
        raise ValueError(f"E-mail inválido para promoção de owner: '{email}'.")

    if auth_mod is None or repo is None:
        fb_auth, fb_repo = _inicializar_firebase_padrao()
        auth_mod = auth_mod or fb_auth
        repo = repo or fb_repo

    user_record = auth_mod.get_user_by_email(email_norm)
    uid = str(user_record.uid)
    existente = repo.obter_usuario(uid)
    papel_anterior = existente.papel if existente else 'inexistente'

    auth_mod.set_custom_user_claims(uid, {'role': 'owner'})

    if existente is None:
        usuario = Usuario(
            uid=uid,
            email=email_norm,
            nome=str(getattr(user_record, 'display_name', '') or ''),
            papel='owner',
        )
    else:
        usuario = existente
        usuario.papel = 'owner'
    repo.salvar_usuario(usuario)

    repo.registrar_auditoria_admin(
        RegistroAuditoriaAdmin(
            log_id=f'cli-{uuid.uuid4().hex[:16]}',
            ator_uid='cli-admin',
            ator_email='cli-admin@local',
            acao='promover_owner',
            alvo_uid=uid,
            motivo=motivo,
            antes={'papel': papel_anterior},
            depois={'papel': 'owner'},
        )
    )
    return uid


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.contas',
        description='Ferramentas administrativas de contas Firebase/Firestore.',
    )
    sub = parser.add_subparsers(dest='comando', required=True)
    p_owner = sub.add_parser(
        'promover-owner',
        help='Promove uma conta existente no Firebase Auth ao papel de proprietário (owner).',
    )
    p_owner.add_argument('email', help='E-mail da conta cadastrada no Firebase Auth.')
    p_owner.add_argument(
        '--motivo',
        default='Bootstrap administrativo via CLI',
        help='Motivo registrado na trilha imutável admin_auditoria.',
    )
    args = parser.parse_args(argv)

    try:
        if args.comando == 'promover-owner':
            uid = promover_owner(args.email, motivo=args.motivo)
            print(f'Conta promovida a owner com sucesso (uid={uid}).')
    except Exception as exc:
        print(f'Erro ao executar comando de contas: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
