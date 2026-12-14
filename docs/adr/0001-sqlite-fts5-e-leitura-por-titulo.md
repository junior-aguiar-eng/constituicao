# ADR-0001 — SQLite + FTS5, leitura por Título e linha do tempo inline

- **Status:** Aprovado
- **Data:** 2026-12-13

## Contexto

A base inicial extraída da captura oficial do STF contém 3.581 nós da CF/88, 1.388 dispositivos com julgados (mediana = 3; 90,5% até 15; 2% acima de 40, com pico de 209) e 9.480 registros jurisprudenciais. Renderizar a Constituição inteira em um único documento gera verticalização excessiva, e um painel lateral permanente de 3ª coluna espreme a leitura para atender apenas os 2% mais densos.

## Decisão

1. Persistir a árvore constitucional e os julgados deduplicados em **SQLite + FTS5** com conexões somente leitura nas rotas `GET` e controle explícito de versão via `PRAGMA user_version`.
2. Apresentar **apenas um Título por vez** (11 seções raiz: Preâmbulo, Títulos I–IX e ADCT), removendo o título anterior de cena ao trocar ou avançar e exibindo pergunta explícita de continuação ao final de cada título.
3. Abrir a **linha do tempo inline logo abaixo do dispositivo clicado** com 3 travas de escala: um dispositivo aberto por vez, janela progressiva (`6 + 10`) e saída sempre acessível (`Recolher ↑` em barra *sticky* e rodapé).
4. Manter estética editorial limpa sem bolinhas/losangos decorativos, com sumário recuado à esquerda e modo *Leitura focada* expandido horizontalmente.

## Consequências

- Leitura limpa e busca sub-20 ms sem banco vetorial ou infraestrutura paga na partida.
- Experiência idêntica entre desktop, tablet e celular, sem 3ª coluna apertada.
- Exige paginação de API (`offset`/`limit`) para os 2% de dispositivos muito densos (ex.: Art. 5º, LV).
