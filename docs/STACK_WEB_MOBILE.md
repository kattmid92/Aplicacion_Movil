# Stack Web + Mobile

Este repo ya puede trabajarse como un stack unico desde la misma raiz:

- `main.py` + `motor/` -> backend/API
- `app_streamlit.py` -> web dashboard
- `mobile/` -> app Flutter para Android

## Flujo local

1. Instala dependencias Python:

```powershell
.\scripts\windows\instalar_deps.bat
```

2. Levanta backend y web:

```powershell
make servir
```

3. Instala dependencias Flutter:

```powershell
make mobile-get
```

4. Corre la app movil contra el backend local:

```powershell
make mobile-run
```

## Comandos utiles

```powershell
make api
make web
make servir
make test
make lint
make mobile-get
make mobile-run
make mobile-build
```

## Notas mobile

- `mobile-run` usa `http://10.0.2.2:8000` porque el emulador Android no ve `localhost`.
- `mobile-build` genera el AAB Android; antes de release cambia la URL placeholder de produccion.
- El entrypoint Flutter consulta `GET /` y `GET /salud`, asi que sirve como smoke test real del backend.

## Siguiente capa recomendada

- Reemplazar el stub de `/prediccion` por prediccion real o un `503`.
- Exponer endpoints especificos para home mobile, fixtures y detalle de partido.
- Mover branding, auth y favoritos al cliente Flutter.
