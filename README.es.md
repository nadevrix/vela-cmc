<div align="center">

<img src="static/assets/logo.svg" width="72" alt="Logo de Vela" />

# Vela

**¿Esta cripto está barata o cara frente a su propia historia?**

[![Demo en vivo](https://img.shields.io/badge/demo-vela--3eo9.onrender.com-17202B?style=flat-square)](https://vela-3eo9.onrender.com)
[![CI](https://github.com/nadevrix/vela-cmc/actions/workflows/ci.yml/badge.svg)](https://github.com/nadevrix/vela-cmc/actions/workflows/ci.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-8C98A6?style=flat-square)](LICENSE)

[English](README.md) · [Evidencia de la API](docs/API_EVIDENCE.md) · [App en vivo](https://vela-3eo9.onrender.com)

</div>

<p align="center">
  <img src="docs/screenshots/01-home.png" width="200" alt="Inicio" />
  <img src="docs/screenshots/02-verdict.png" width="200" alt="¿Está barata?" />
  <img src="docs/screenshots/04-history.png" width="200" alt="¿Qué pasó antes?" />
  <img src="docs/screenshots/03-simulator.png" width="200" alt="Simulador" />
</p>

Proyecto para **Build with CMC: API Hackathon, Round 2 (DoraHacks)**, track **Markets and Trading Tools**.

## Qué hace

Cada cripto se dibuja como una **vela**: su altura es el precio de hoy dentro de su rango de 90 días. **Vela corta = barata, vela alta = cara.** Al tocarla, la app responde cinco preguntas:

1. **¿Está barata?** Veredicto en una palabra, distancia a su promedio del mes, rango de 90 días y gráfica táctil.
2. **¿Qué pasó antes?** "7 de 10 subieron": un punto por cada momento parecido en los últimos 6 meses, calculado con pandas y NumPy sobre el histórico real de CoinMarketCap.
3. **¿Qué dice la IA?** Comprar, esperar o evitar, con su probabilidad y sus 3 razones.
4. **Pruébalo sin arriesgar.** Simulador con dinero ficticio: seguir la vela frente a comprar y esperar, con comisiones y precios reales.
5. **¿Dónde se compra?** Pares on-chain reales de la API DEX de CMC, con logos del exchange y de la red, y enlace a CMC DexScan.

Además tiene modo **Fácil / Técnico**, **avisos al teléfono** (ntfy, Telegram o navegador) con revisión automática del mercado, una pestaña **Datos** con cada llamada a CMC y su JSON, y se instala en el teléfono como app (PWA).

## Vela IA

<p align="center"><img src="docs/screenshots/08-ai.png" width="220" alt="Piloto IA" /> <img src="docs/screenshots/09-ai-step.png" width="220" alt="¿Qué dice la IA?" /></p>

Un modelo (regresión logística en NumPy, explicable) entrenado con **12 meses de precios reales de 25 criptos** de CoinMarketCap. Estima la probabilidad de que una cripto suba en 14 días y muestra las 3 razones principales. **Se reentrena cada semana** con lo que ya pasó, y solo se evalúa en semanas que no había visto.

- **Piloto IA:** con $1.000 virtuales, del 7 sep al 8 dic, terminó en **$845 (−15,5%)** frente a **$692 (−30,8%)** de comprar y esperar. Al reentrenarse con las pérdidas de septiembre y octubre, **pasó a efectivo el 26 de octubre** y esquivó la caída de noviembre.
- **Boletín honesto:** acierta la dirección el 49% de las veces (en un mercado que cayó, decir siempre "baja" acertaba el 73%). Por eso la app muestra **confianza baja**: hoy su valor es saber cuándo salir, no elegir ganadoras.

## Datos honestos

- En vivo nunca se muestran datos de ejemplo: si CMC rechaza una consulta (por ejemplo, cuando la key vuelve al plan Basic), Vela usa una **foto fechada de datos reales de CMC** y muestra su fecha.
- Una cripto barata cuya historia dice que siguió cayendo se marca **Cayendo**, no **Barata**.
- Cada probabilidad indica en cuántos casos se basa.
- Las stablecoins se excluyen.
- El simulador muestra cuándo la señal pierde. Hoy, en BTC, SOL y ZEC, esperar le ganó a la regla. Por eso Vela **no invierte sola**: primero hay que validar la estrategia y, solo si gana de forma consistente, ofrecer un bot sin custodia que opere en la cuenta del propio usuario.

## Endpoints de CoinMarketCap

`listings/latest` · `quotes/historical` (v3) · `dex/spot-pairs/latest` (v4) · `cryptocurrency/info` (v2) · `fear-and-greed/latest` (v3) · `quotes/latest` (v2) + `map` para la búsqueda. Si el plan no incluye `market-pairs/latest` ni `gainers-losers`, la app usa respaldos.

La tabla completa, la nota sobre qué permitió la API y dónde estorbó, y la metodología estadística están en el [README en inglés](README.md#coinmarketcap-api-usage). Las respuestas reales están en [`docs/API_EVIDENCE.md`](docs/API_EVIDENCE.md).

## Ejecutar en local

```bash
git clone https://github.com/nadevrix/vela-cmc.git && cd vela-cmc
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # agrega tu CMC_PRO_API_KEY (opcional)
uvicorn app.main:app --reload
```

Abre http://localhost:8000. Sin API key arranca en **modo demostración** con datos de ejemplo.

Tests (sin conexión, no gastan créditos): `python -m unittest -v`

## Desplegar

El repo incluye [`render.yaml`](render.yaml). En Render: **New → Blueprint**, elige el repo y escribe `CMC_PRO_API_KEY` en el panel. Cada `git push` a `main` redespliega.

## Costo

Gracias a la caché del servidor, el gasto en CMC **no crece con el número de usuarios**. Para el top 50 son unos 15 mil créditos al mes más la búsqueda de pares DEX bajo demanda: cabe en el plan Builder de CMC (~$29/mes) más un servidor pequeño (~$7/mes).

## Guion de demo (3 minutos)

1. **Inicio (en la computadora):** lista de velas a la izquierda y detalle a la derecha. El medidor marca miedo extremo.
2. **Zcash:** ① la vela y la gráfica → ② "7 de 10 subieron" → ③ la IA dice *Evitar* y explica por qué. Hay contradicción con ②, y eso es lo interesante: la historia de la moneda dice una cosa y el mercado completo otra.
3. **Piloto IA:** con $1.000 virtuales en semanas que nunca vio, terminó en $845 frente a $692 de comprar y esperar. Señala en las barras el **26 de octubre**: ahí la IA aprendió a quedarse en efectivo. Luego abre el boletín: confianza baja, explicada sin rodeos.
4. **¿Dónde se compra?:** pares reales de la API DEX → *Ver* abre CMC DexScan.
5. Cambia a **Técnico** para ver los mismos datos en números.
6. **Avisos:** con ntfy abierto en el teléfono, toca *Enviar aviso* y deja que llegue en vivo.
7. **Datos:** cada llamada a CMC con sus créditos y su JSON.

---

[MIT](LICENSE) · Datos © CoinMarketCap · *Herramienta educativa, no es asesoría financiera.*
