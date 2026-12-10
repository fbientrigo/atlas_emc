# atlas_emc
Herramientas y notas del sistema EMP / lpGBT de ATLAS TGC Charge Monitoring.

Abre la [guía de operación en GitHub Pages](https://fbientrigo.github.io/atlas_emc/) para leer registros, iniciar una captura o ubicar el CSV.

| Carpeta | Contenido |
|---|---|
| [capture](capture/) | CLI `emp`, lectura directa, monitor, diagnóstico IC y captura en ráfagas. |
| [airhdl](airhdl/) | Export AirHDL rev29 de CMB, [adquisición FIFO](airhdl/fifo-acquisition/) con comandos de captura y resumen para el uplink 10, y lector de snapshot. |
| [puzzledWizards](puzzledWizards/) | Generador, mapas y [CLIs recuperadas de la Trenz](puzzledWizards/compilados/). |
| [docs/recuperacion](docs/recuperacion/) | Guías, diagnóstico y fuentes del sitio. |
| [atlas_epos](atlas_epos/) | Herramientas de [AtlasEpos](https://gitlab.cern.ch/atlas-dcs-emp) para preparar overlays desde XSA. |
| [epos-firmware](epos-firmware/) | Fuentes y Tcl para Vivado 2023.2. |
| [ChargeMonitoringSystem_obsidian](ChargeMonitoringSystem_obsidian/) | Notas históricas de hardware y desarrollo. |

## Links
- [Backup of SD](https://cernbox.cern.ch/files/spaces/eos/user/f/ftrigofa/backup_epos/sd_empos.pmfx)
- [LpGBT](https://gitlab.cern.ch/gbt-fpga/lpgbt-fpga)
- [Documentation LpGbt](https://lpgbt-fpga.web.cern.ch/doc/html/)

