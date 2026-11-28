# SIGEN

Sistema de nómina para el sector público. Aplicación web hecha en Python con Streamlit, con datos en SQLite.

## Requisitos
- Python 3.14.7 (o una versión cercana)
- Las librerías de `requirements.txt`

## Instalación
    cd carpeta_de_SIGEN
    python -m pip install -r requirements.txt

## Cómo iniciar
    python -m streamlit run app.py
Se abre en el navegador en http://localhost:8501.

## Acceso público para demostraciones
Con `cloudflared` instalado, se hace doble clic en `Iniciar_SIGEN_publico.bat`.
Se abren dos ventanas; en la del enlace público aparece una dirección que termina en `trycloudflare.com`.
Cambia cada vez que se inicia y funciona mientras las ventanas estén abiertas.

## Usuarios y roles
- **Administrador:** todo, incluida la página Usuarios, abrir y cerrar periodos.
- **Digitador:** todos los módulos, excepto Usuarios y lo reservado al Administrador.
- **Consulta:** solo lectura; entra con usuario y clave, sin código.

Administrador y Digitador entran con clave y código de una aplicación autenticadora.

## Estructura
- `app.py`: acceso, verificación en dos pasos y menú.
- `pages/`: una página por módulo (empleados, novedades, liquidación, reportes, integración, parámetros).
- `core_liquidacion.py`, `liquidacion_final.py`: motor de liquidación.
- `integracion_*.py`, `financiera_sim.py`: integración contable y Financiera simulada.
- `seguridad.py`, `permisos_ui.py`: claves cifradas, permisos y modo de solo lectura.
- `estilo.py`, `inicio.py`, `sel_vacio.py`: apariencia y comportamiento común.
- `mantenimiento/`: scripts de creación, ajuste y diagnóstico de la base de datos. Se ejecutan desde la carpeta de SIGEN, por ejemplo `python mantenimiento\nombre.py`.
- `.streamlit/config.toml`: tema claro fijo.

## Datos
- `sigen.db`: base de datos del sistema.
- `financiera_sim.db`: Financiera simulada.
- Ambos son archivos locales. Para hacer una copia de seguridad, usar la función de copia de SQLite, que es segura con el sistema en uso.
