<p align="center">
  <img src="docs/banner.jpg" alt="TensuraGame - GamePy Banner" width="700px" style="border-radius: 12px; box-shadow: 0 8px 30px rgba(0, 0, 0, 0.4);" />
</p>

<h1 align="center">GamePy - TensuraGame Python Web</h1>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/pygame--ce-2.5.8-00A86B?style=for-the-badge" alt="pygame-ce" />
  <img src="https://img.shields.io/badge/Pygbag-0.9.3_WASM-6F42C1?style=for-the-badge" alt="Pygbag" />
  <img src="https://img.shields.io/badge/Pytest-9.2.0-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white" alt="Pytest" />
  <img src="https://img.shields.io/badge/Ruff-0.17.7-D7FF64?style=for-the-badge&logo=ruff&logoColor=black" alt="Ruff" />
  <img src="https://img.shields.io/badge/TypeScript-API-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript" />
  <img src="https://img.shields.io/badge/Neon-PostgreSQL-00E599?style=for-the-badge&logo=postgresql&logoColor=black" alt="Neon PostgreSQL" />
  <img src="https://img.shields.io/badge/Vercel-Static_%2B_Serverless-000000?style=for-the-badge&logo=vercel&logoColor=white" alt="Vercel" />
</p>

<p align="center">
  Port completo e modular em Python + pygame-ce do RPG 2D pixel art autoral TensuraGame, compilado para WebAssembly via Pygbag para rodar no PC (1 clique) e direto no navegador, reaproveitando contratos JSON e ~600 assets otimizados do projeto original em Java.
</p>

---

## Problema

O projeto original ([TensuraGame](https://github.com/ThyagoToledo/TensuraGame)) foi construido em Java 17 sobre a engine autoral IgnisEngine. Apesar de contar com 23 contratos JSON, 6 arcos narrativos e centenas de sprites e efeitos sonoros, rodar ou demonstrar o jogo exigia JDK 17, Maven e abertura do Editor JavaFX. Alem disso, controladores criticos cresceram como monolitos (`BattleDirector.java` com 139 KB e `ExplorationDirector.java` com 85 KB), e o pacote bruto de midia somava cerca de 246 MB (138,52 MB de arquivos fonte, 73,81 MB de sprites e 33,37 MB de WAV), inviabilizando carregamento web.

## Abordagem e Decisoes Tecnicas

- **Python + `pygame-ce` + Pygbag em vez de reescrever em JavaScript**: mantem a mesma base de codigo para execucao nativa no Windows (`iniciar_jogo.bat`) e WebAssembly no navegador (`async def main` com `await asyncio.sleep(0)`), sem duplicar simulacao de combate ou fisica.
- **Pipeline de otimizacao em build (`tools/sync_assets.py` e `tools/convert_audio_ogg.py`)**: exclusao de `source/` e 36 arquivos intermediarios/GIFs redundantes, conversao dos 33 WAV para OGG Vorbis via `ffmpeg` e quantizacao RGBA (`FASTOCTREE` 256 cores sem dithering) nos PNGs acima de 32 KB em `backgrounds/`, `cutscenes/`, `vfx/` e `portraits/`, mantendo intactos sprites pequenos e todos os caminhos `.png` dos 23 JSONs.
- **Separacao estrita de camadas e nomenclatura em ingles**: pacotes `src/domain/` e `src/persistence/` sao 100% livres de `pygame`, testaveis offline no `pytest` e limitados a modulos abaixo de 350 linhas, enquanto textos de UI e dialogos preservam o portugues original dos JSONs.
- **Persistencia local nativa no IndexedDB + Neon Postgres reservado para dados compartilhados**: saves atomicos em JSON (`.tmp` + `os.replace`, migracoes `V1 -> V2 -> V3` e backup `.bak`) sao sincronizados automaticamente pelo template Pygbag com o IndexedDB do navegador, deixando o Neon Postgres exclusivamente para ranking por arco, estatisticas agregadas e backup opcional em nuvem.

## Resultados Medidos

- **Reducao do pacote de runtime**: de ~246 MB no projeto bruto (`138,52 MB` `source/` + `73,81 MB` sprites + `33,37 MB` WAV) para **14,74 MB** em disco (`14,61 MB` assets + `0,13 MB` JSONs), gerando um bundle WebAssembly `gamepy.apk` de **14,49 MB** (`14,10 MB` em `.tar.gz`), abaixo da meta de 25 MB para todos os 6 arcos.
- **Compressao de audio**: `33,37 MB` (33 WAVs) reduzidos para **1,49 MB** (3 musicas + 30 efeitos em OGG Vorbis).
- **Validacao real no navegador (Estagio 0B)**: carregamento sem erros de console nem falhas de rede, movimento com colisao AABB nas paredes reais de `cave-seal-map.json`, desbloqueio de audio OGG apos interacao e persistencia de save em IndexedDB comprovada entre reloads (`Visitas salvas: 1 -> 2` e coordenadas preservadas).
- **Descobertas tecnicas validadas empiricamente no Pygbag 0.9.3**:
  - `pygame-ce` em Emscripten nao decodifica WebP (`SDL2_image` sem `libwebp`), validando a escolha por PNG256 quantizado.
  - `pygbag 0.9.3` le `pygbag.ini` (nao `.pygbagignore`) e requer `browserfs.min.js` empacotado localmente em `static/` junto a um template customizado com sincronizacao explicita de `saves/` no IndexedDB.

## O Que Eu Faria Diferente

- Auditar o suporte real de codecs e o template da versao exata do Pygbag em um smoke test automatizado antes de projetar o pipeline de imagens e persistencia, evitando assumir compatibilidade com WebP ou montagem automatica de `IDBFS` por documentacao de versoes anteriores.
- Definir a convencao de identificadores em ingles no primeiro commit de codigo, reduzindo retrabalho de refatoracao antes da escrita dos modulos de dominio e cenas.

---

<details>
  <summary><b>Estrutura de Diretorios</b></summary>

```text
GamePy/
├── iniciar_jogo.bat           # Launcher Windows (valida .venv e executa main.py)
├── main.py                    # Ponto de entrada async (desktop + Pygbag WASM)
├── pygbag.ini                 # Exclusoes de empacotamento web do Pygbag 0.9.3
├── pyproject.toml             # Configuracao do Ruff e Pytest
├── requirements.txt           # Dependencias fixadas (pygame-ce, pygbag, pytest, Pillow, ruff)
├── assets/                    # 602 assets otimizados (sprites, UI 9-slice, OGG, fonte TTF PT-BR)
├── data/                      # 23 contratos JSON sincronizados do TensuraGame
├── docs/                      # Banner e documentacao estatica (excluida do bundle web)
├── static/                    # Arquivos estaticos copiados para build/web (browserfs.min.js)
├── src/
│   ├── domain/                # Regras puras (sem import de pygame)
│   ├── persistence/           # Save atomico, backup e migracoes V1->V2->V3
│   ├── engine/                # Loop async, cache de assets, audio OGG, camera, UI 9-slice
│   └── scenes/                # Cenas jogaveis e overlays
├── tools/                     # sync_assets.py, convert_audio_ogg.py, pygbag_default.tmpl
├── tests/                     # Suite pytest (integridade case-sensitive, colisao, saves, cota 25 MB)
└── .github/workflows/ci.yml   # CI: ruff + pytest + build Pygbag < 25 MB
```

</details>

<details>
  <summary><b>Como Executar Localmente</b></summary>

### Pre-requisitos
- Python 3.11+
- FFmpeg (apenas se precisar reconverter WAVs originais via `tools/convert_audio_ogg.py`)

### Desktop (Windows)
1. Crie e ative o ambiente virtual na pasta `GamePy/`:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\pip install -r requirements.txt
   ```
2. Execute com 1 clique via `iniciar_jogo.bat` ou pelo terminal:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```

### Build Web (Pygbag)
```powershell
.\.venv\Scripts\python.exe -m pygbag --build --template tools\pygbag_default.tmpl .
.\.venv\Scripts\python.exe -m http.server 9000 --bind 127.0.0.1 --directory build\web
```
Acesse `http://127.0.0.1:9000` no navegador (evite `http://localhost:8xxx`, pois o Pygbag redireciona requisicoes de CDN para `localhost:8000` nesse prefixo).

</details>

<details>
  <summary><b>Lint, Testes e Pipeline de Assets</b></summary>

```powershell
# Lint deterministico
.\.venv\Scripts\ruff.exe check .

# Suite automatizada (integridade case-sensitive de assets, teto 25 MB, fisica e save)
.\.venv\Scripts\pytest.exe -v

# Re-sincronizar assets do TensuraGame (somente leitura na origem)
.\.venv\Scripts\python.exe tools\sync_assets.py --source ..\..\IgnisEngine-main\projects\TensuraGame\project
.\.venv\Scripts\python.exe tools\convert_audio_ogg.py --source ..\..\IgnisEngine-main\projects\TensuraGame\project
```

</details>

---

<p align="center">
  <a href="https://github.com/ThyagoToledo">
    <img src="https://github.com/ThyagoToledo.png" width="120" style="border: 3px solid #8a5cf5; border-radius: 8px; box-shadow: 0 0 15px #8a5cf5;" alt="ThyagoToledo" />
  </a>
  <br />
  <sub><b>Autor: ThyagoToledo</b></sub>
</p>
