# Compilación y releases

[Full native product rehearsal](../.github/workflows/native-product-rehearsal.yml) prueba los paquetes del intérprete con el host oficial fijado en **OBS Studio 33.1.0-beta1**. Incluye arranque desde el filtro, panel flotante, audio sintético de extremo a extremo, Whisper y Argos en frío y con caché local, Piper, recuperación de la radio y cierre. No equivale a una prueba con micrófono, celular o equipo físico.

| Plataforma | Runner | Instalador |
| --- | --- | --- |
| Windows x64 | windows-2022 | ZIP |
| macOS Intel | macos-15-intel | PKG |
| macOS Apple Silicon | macos-26 | PKG |

## Ensayar y publicar

1. Abre un PR contra `main` o ejecuta manualmente el workflow desde Actions para validar la matriz. No se suben instaladores en estas ejecuciones.
2. Tras aprobar la versión y fusionar el código, crea un tag SemVer que apunte al commit verificado de `main`, por ejemplo `git tag v0.0.1 <commit>` y `git push origin refs/tags/v0.0.1`. Los sufijos `-alpha.1`, `-beta.1` o `-rc.1` producen un prerelease.
3. El tag ejecuta nuevamente los tres ensayos y toma los archivos exactos probados de esa misma ejecución. Verifica tres instaladores, sus tres archivos de fuente correspondiente y el manifiesto SHA-256. Si falta algo o falla una plataforma, no publica.
4. Solo el último job tiene permiso para crear el Release. Sube los siete archivos a un borrador y verifica los SHA-256 informados por GitHub antes de cambiarlo a público. Nunca sobrescribe un release ni un borrador existente. Si falla la subida, revisa el borrador en lugar de publicarlo a mano.

El workflow anterior queda para pruebas del filtro de captura, sin publicar. No uses sus binarios como instaladores del intérprete ni habilites la variable antigua de distribución.

## Instalación y firma

Sigue los pasos del [README](../README.md) y verifica SHA256SUMS.txt. Los modelos se preparan en el primer uso; no se incluyen pesos en los instaladores. Windows usa el ZIP del plugin; macOS instala en la carpeta de plugins de OBS del usuario actual.

En macOS los binarios tienen firma ad hoc, pero los PKG no están notarizados con Apple. No desactives Gatekeeper. El [script de firma](../obs/sign-macos.sh) se conserva como base para integrar Developer ID y notarización; no se usa en estos releases nativos y requerirá ensayar esa variante exacta antes de publicarla.

La validación física del micrófono, de la LAN y del celular queda documentada en [TASKS.md](../TASKS.md), pero no es una puerta automática del release.
