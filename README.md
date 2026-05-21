# Ejercicio de Memoria Conversacional - LIDR

## Decisiones de Arquitectura

- **Procesamiento de Adjuntos (Camino B):** Se extrae el contenido de los archivos y se concatena al `transcript` usando delimitadores claros. Esto optimiza el control de los tokens y desacopla la API del almacenamiento del proveedor de IA.
- **Extractor de Metadatos:** Se diseña bajo la estrategia de extractor estructurado, asegurando que el estado del objeto de datos mantenga tipado fuerte e integridad entre turnos.
