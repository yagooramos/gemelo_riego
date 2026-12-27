# Política de seguridad

## Versiones con soporte

Solo se corrige la última versión publicada en `main` (ahora, la 0.19).

## Avisar de una vulnerabilidad

No abras un *issue* público. En la pestaña **Security** de este repositorio, pulsa **Report a vulnerability** y cuenta:

- qué ocurre y qué podría conseguir un atacante;
- los pasos para reproducirlo;
- la versión y el sistema operativo.

El proyecto lo mantiene una sola persona en su tiempo libre, así que no se garantiza un plazo de respuesta.

## Límites conocidos

- El gemelo está pensado para usarse en la propia máquina: escucha en `127.0.0.1` y no tiene usuarios ni TLS (requisito REQ-0084, pendiente). No lo expongas a Internet. Si un equipo de campo se conecta desde otra máquina, pon delante un proxy con TLS y control de acceso.
- Los equipos de campo se identifican con una clave. Trátala como una contraseña y da de baja el equipo si se filtra.
- El control de riego todavía no se ha probado con equipos reales. No lo uses como única protección de una instalación.
