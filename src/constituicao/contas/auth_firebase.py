"""Autenticação Firebase Auth, Session Cookie e sincronização de contas (Etapa S1)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import secrets
from typing import Any, Protocol

from .modelos import PAPEIS_VALIDOS, Usuario, agora_utc_iso
from .repositorio import RepositorioContas

DURACAO_SESSAO_PADRAO = dt.timedelta(days=7)


class AuthFirebaseError(RuntimeError):
    """Erro base de autenticação Firebase."""


class SessaoInvalidaError(AuthFirebaseError):
    """Token ID ou Session Cookie inválido, expirado ou revogado."""


@dataclasses.dataclass(slots=True, frozen=True)
class IdentidadeFirebase:
    """Identidade verificada criptograficamente pelo Firebase Auth."""

    uid: str
    email: str
    nome: str = ''
    email_verified: bool = False
    role: str = 'leitor'

    def __post_init__(self) -> None:
        if self.role not in PAPEIS_VALIDOS:
            object.__setattr__(self, 'role', 'leitor')


class ProvedorAuthFirebase(Protocol):
    """Interface de verificação de tokens/sessões Firebase (real ou mock em memória)."""

    def verify_id_token(self, id_token: str) -> IdentidadeFirebase: ...

    def create_session_cookie(
        self, id_token: str, *, expires_in: dt.timedelta = DURACAO_SESSAO_PADRAO
    ) -> str: ...

    def verify_session_cookie(
        self, session_cookie: str, *, check_revoked: bool = True
    ) -> IdentidadeFirebase: ...

    def revoke_refresh_tokens(self, uid: str) -> None: ...

    def delete_user(self, uid: str) -> None: ...

    def set_user_role(self, uid: str, role: str) -> None: ...


def _identidade_de_claims(decoded: dict[str, Any]) -> IdentidadeFirebase:
    uid = str(decoded.get('uid') or decoded.get('sub') or '').strip()
    email = str(decoded.get('email') or '').strip().lower()
    if not uid or not email:
        raise SessaoInvalidaError('Token Firebase sem uid ou e-mail válido.')
    role_raw = str(decoded.get('role') or 'leitor').strip().lower()
    role = role_raw if role_raw in PAPEIS_VALIDOS else 'leitor'
    return IdentidadeFirebase(
        uid=uid,
        email=email,
        nome=str(decoded.get('name') or '').strip()[:120],
        email_verified=bool(decoded.get('email_verified', False)),
        role=role,
    )


class ProvedorAuthFirebaseReal:
    """Implementação oficial baseada no Firebase Admin SDK (`firebase_admin.auth`)."""

    def __init__(self) -> None:
        import firebase_admin
        from firebase_admin import auth as fb_auth

        if not firebase_admin._apps:
            firebase_admin.initialize_app()
        self._auth = fb_auth

    def verify_id_token(self, id_token: str) -> IdentidadeFirebase:
        try:
            decoded = self._auth.verify_id_token(id_token, check_revoked=True)
        except Exception as exc:
            raise SessaoInvalidaError('Token de autenticação inválido ou expirado.') from exc
        return _identidade_de_claims(decoded)

    def create_session_cookie(
        self, id_token: str, *, expires_in: dt.timedelta = DURACAO_SESSAO_PADRAO
    ) -> str:
        try:
            return str(self._auth.create_session_cookie(id_token, expires_in=expires_in))
        except Exception as exc:
            raise SessaoInvalidaError('Não foi possível emitir cookie de sessão Firebase.') from exc

    def verify_session_cookie(
        self, session_cookie: str, *, check_revoked: bool = True
    ) -> IdentidadeFirebase:
        try:
            decoded = self._auth.verify_session_cookie(session_cookie, check_revoked=check_revoked)
        except Exception as exc:
            raise SessaoInvalidaError('Sessão expirada ou revogada.') from exc
        return _identidade_de_claims(decoded)

    def revoke_refresh_tokens(self, uid: str) -> None:
        self._auth.revoke_refresh_tokens(uid)

    def delete_user(self, uid: str) -> None:
        self._auth.delete_user(uid)

    def set_user_role(self, uid: str, role: str) -> None:
        if role not in PAPEIS_VALIDOS:
            raise AuthFirebaseError(f"Papel inválido: '{role}'.")
        user_record = self._auth.get_user(uid)
        claims = dict(user_record.custom_claims or {})
        claims['role'] = role
        self._auth.set_custom_user_claims(uid, claims)


class ProvedorAuthMemoria:
    """Implementação determinística em memória para testes automatizados (sem rede)."""

    def __init__(self) -> None:
        self._tokens: dict[str, IdentidadeFirebase] = {}
        self._sessoes: dict[str, tuple[IdentidadeFirebase, int]] = {}
        self._versao_revogacao: dict[str, int] = {}
        self.usuarios_excluidos: list[str] = []
        self.claims_atualizadas: dict[str, str] = {}

    def registrar_token(self, id_token: str, identidade: IdentidadeFirebase) -> None:
        self._tokens[id_token] = identidade

    def verify_id_token(self, id_token: str) -> IdentidadeFirebase:
        ident = self._tokens.get(id_token)
        if ident is None:
            raise SessaoInvalidaError('Token de autenticação inválido.')
        return ident

    def create_session_cookie(
        self, id_token: str, *, expires_in: dt.timedelta = DURACAO_SESSAO_PADRAO
    ) -> str:
        del expires_in
        ident = self.verify_id_token(id_token)
        cookie = f'fb-sess-{secrets.token_urlsafe(18)}'
        versao = self._versao_revogacao.get(ident.uid, 0)
        self._sessoes[cookie] = (ident, versao)
        return cookie

    def verify_session_cookie(
        self, session_cookie: str, *, check_revoked: bool = True
    ) -> IdentidadeFirebase:
        item = self._sessoes.get(session_cookie)
        if item is None:
            raise SessaoInvalidaError('Sessão inválida ou inexistente.')
        ident, versao_emitida = item
        if check_revoked and self._versao_revogacao.get(ident.uid, 0) != versao_emitida:
            raise SessaoInvalidaError('Sessão revogada.')
        return ident

    def revoke_refresh_tokens(self, uid: str) -> None:
        self._versao_revogacao[uid] = self._versao_revogacao.get(uid, 0) + 1

    def delete_user(self, uid: str) -> None:
        self.revoke_refresh_tokens(uid)
        self._tokens = {k: v for k, v in self._tokens.items() if v.uid != uid}
        self._sessoes = {k: v for k, v in self._sessoes.items() if v[0].uid != uid}
        self.usuarios_excluidos.append(uid)

    def set_user_role(self, uid: str, role: str) -> None:
        if role not in PAPEIS_VALIDOS:
            raise AuthFirebaseError(f"Papel inválido: '{role}'.")
        self.claims_atualizadas[uid] = role
        for tok, ident in list(self._tokens.items()):
            if ident.uid == uid:
                self._tokens[tok] = IdentidadeFirebase(
                    uid=ident.uid,
                    email=ident.email,
                    nome=ident.nome,
                    email_verified=ident.email_verified,
                    role=role,
                )
        for cook, (ident, ver) in list(self._sessoes.items()):
            if ident.uid == uid:
                self._sessoes[cook] = (
                    IdentidadeFirebase(
                        uid=ident.uid,
                        email=ident.email,
                        nome=ident.nome,
                        email_verified=ident.email_verified,
                        role=role,
                    ),
                    ver,
                )


def sincronizar_usuario_login(
    identidade: IdentidadeFirebase,
    repo: RepositorioContas,
    *,
    aceitou_termos: bool = False,
    radar_optin: bool | None = None,
) -> Usuario:
    """Cria ou atualiza o perfil do usuário no repositório após login validado."""
    existente = repo.obter_usuario(identidade.uid)
    agora = agora_utc_iso()
    if existente is None:
        usuario = Usuario(
            uid=identidade.uid,
            email=identidade.email,
            nome=identidade.nome,
            papel=identidade.role,
            termos_aceitos_em=agora if aceitou_termos else None,
            lgpd_radar_optin=bool(radar_optin) if radar_optin is not None else False,
            criado_em=agora,
            atualizado_em=agora,
        )
        return repo.salvar_usuario(usuario)

    existente.email = identidade.email
    if identidade.nome:
        existente.nome = identidade.nome
    # Custom Claim de papel elevado prevalece; nunca rebaixa owner/editor por omissão
    if identidade.role in {'editor', 'owner'}:
        existente.papel = identidade.role
    if aceitou_termos and not existente.termos_aceitos_em:
        existente.termos_aceitos_em = agora
    if radar_optin is not None:
        existente.lgpd_radar_optin = bool(radar_optin)
    return repo.salvar_usuario(existente)
