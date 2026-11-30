# Fuentes y acceso institucional

| Fuente | Alcance verificado | Uso en esta API |
| --- | --- | --- |
| Archivo Nacional de Identificación (ANI) de la Registraduría | Consulta biográfica para entidades autorizadas. El trámite pide justificar la finalidad y presentar documentación técnica. La Registraduría publica tarifas por registro. | La URL técnica, los campos y las credenciales de producción dependen del acceso que conceda la entidad. |
| Certificado de vigencia de la Registraduría | Trámite web oficial gratuito que pide el número y la fecha de expedición. | Entrada de consulta para el titular. |
| Documento aportado o registro propio del cliente | Nombres y apellidos aportados por el titular o disponibles en un registro propio autorizado. | Fuente implementada para consulta con autorización vigente. |
| DIVIPOLA del DANE | Datos abiertos de departamentos, municipios y otras unidades territoriales. | Catálogo geográfico incluido con atribución y licencia. |

## Solicitud de acceso a la Registraduría

La ruta pública para iniciar el trámite es **Requisitos para la consulta de base de datos biográfica**. La organización interesada debe justificar su finalidad y tramitar las condiciones con la Registraduría. La entidad publica también sus tarifas y procedimientos de habilitación técnica. [Requisitos oficiales](https://registraduria.gov.co/Consulta-la-base-de-datos-biograficas-que-produce-y-administra-la-Registraduria.html) · [Tarifas vigentes](https://www.registraduria.gov.co/Tarifas-vigentes.html) · [Resolución 27145 de 2023](https://www.registraduria.gov.co/IMG/pdf/20231124_resolucion-27145.pdf)

Para integrar el servicio institucional, solicita a la Registraduría la URL del ambiente habilitado, el manual técnico, las credenciales de ese ambiente, los campos permitidos y las condiciones de conservación. La API Key creada por `identidad-co` identifica a un cliente de este proyecto.

El certificado gratuito se solicita por el portal oficial y sirve para acreditar el estado del documento en ese trámite. [Certificado de vigencia](https://certvigenciacedula.registraduria.gov.co/)

## Datos y autorización

La carga requiere una referencia a la autorización y su finalidad. La organización conserva la evidencia original. Un ID emitido por la aplicación vincula la consulta con esa referencia, el cliente, el número y la caducidad. La Ley 1581 establece requisitos de finalidad, acceso restringido y autorización con las excepciones previstas en la ley. [Ley 1581 en el Gestor Normativo](https://www1.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=49981)

El catálogo territorial procede del DANE, conserva su atribución y se redistribuye con su licencia CC BY-SA 4.0. Se renombraron columnas y se normalizaron coordenadas. [Fuente del catálogo](https://www.datos.gov.co/Mapas-Nacionales/DIVIPOLA-C-digos-municipios/gdxc-w37w) · [Licencia](https://creativecommons.org/licenses/by-sa/4.0/)
