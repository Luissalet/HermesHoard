# Cuaderno de viaje

Una página para el móvil donde dejas fotos, notas de voz y frases, y que cada día se convierte en una página de cuaderno.

## Ponerlo en el móvil

1. El teléfono tiene que llegar a Hermes por HTTPS. Lo más cómodo es una red privada entre tus equipos que publique el puerto 5221 con su certificado. Arranca Hermes con `HERMES_ALLOWED_HOSTS` y el nombre de esa red, por ejemplo `HERMES_ALLOWED_HOSTS=*.example.net`.
2. Abre `https://<equipo>:5221/cuaderno/` una vez. Desde un ordenador, **Abrir en el móvil**, en los tres puntos, enseña esa dirección para escanearla. Cuando dice «Ya funciona sin red», el teléfono ya tiene todo lo que necesita y el servidor puede apagarse.
3. Contesta que sí a «¿Ponerlo en la pantalla de inicio?». La opción sigue después en el botón de los tres puntos y en el menú del navegador, como *Instalar aplicación* o *Añadir a pantalla de inicio*. Si Hermes ya está instalado en ese teléfono, el navegador no lo ofrece y hay que usar su menú.
4. La primera vez que dejas algo pregunta si quieres guardar el lugar. Puedes cambiarlo después en los tres puntos.

Mantén pulsado el icono para ir directo a Foto, Voz o Escribir.

## Lo que dejas

Cada cosa se escribe en el almacenamiento del teléfono antes de decir que está guardada. Arriba a la derecha se lee cómo va: «Sin red, 3 guardados», «Subiendo 2» o «Todo subido». Tócalo para ver la lista, subir ahora, elegir si los originales esperan al wifi o guardar una copia en la carpeta de descargas del teléfono.

- La subida va por trozos con suma de comprobación. Un corte sigue donde se quedó.
- Una foto grande manda primero una copia ligera, suficiente para la página del día, y luego el original.
- Una grabación se guarda segundo a segundo. Si la app se cierra a mitad, al volver a abrirla está lo grabado. Una frase a medio escribir también.
- Con la app cerrada, un navegador que lo permita manda lo pendiente al volver la red.
- El teléfono conserva los originales ya subidos tres días, hasta 1 GB, y pregunta al servidor si los tiene. Si falta alguno, lo vuelve a mandar. Si el teléfono se llena, son los primeros en irse, y hay una reserva de 32 MB para unas fotos más.

## La hora y el lugar

La hora es la que escribió la cámara y, si no está, la del teléfono. Lo que ocurre antes de las cuatro de la madrugada pertenece al día anterior.

El lugar sale del archivo o del teléfono. Android quita el lugar a las fotos que se eligen en la galería desde una página web. Esas toman el nombre del lugar de lo que dejaste a menos de cuarenta minutos. Las que haces con el botón Foto llevan el del teléfono.

Los nombres de los lugares y los mapas salen de datos que van con Hermes. No se consulta nada fuera.

## Notas de voz

Boltagon las pasa a texto en tu equipo. Hermes lo busca en `http://127.0.0.1:5253`, y con `HERMES_VOICE_URL` se le da otra dirección. Mientras no contesta, la nota dice «Aún sin escribir», se puede escuchar y escribir a mano, y se transcribe en cuanto vuelve.

## La página del día

A partir de las 22:30 Hermes prepara la página de hoy y las de los días anteriores que falten. También la hace cuando pulsas **Hacer la página**. Deja fuera las fotos movidas y las que repiten otra, abre con la mejor y reparte el resto junto a lo que contaste a esa hora.

El texto son tus frases, sin muletillas ni repeticiones. **Pasar el texto a limpio** pide al modelo de la familia que las ordene. Hermes compara el resultado palabra por palabra y lo rechaza si aparece algo que no dijiste. Las dos versiones se quedan.

**Conservar** la guarda, **Descartar** la quita y **Corregir** deja tocar un párrafo, una foto o el título. Todo se puede deshacer. Una página conservada o corregida no cambia sola: lo que llega después se ofrece aparte y entra si pulsas **Añadir**.

## El libro

En los tres puntos, **Libro** reúne las páginas. **Leer** lo abre entero en el navegador. Los archivos son un PDF para leer, un PDF para imprenta con sangre y cubierta, y una copia web: una carpeta con la página, las fotos y las grabaciones que se abre en cualquier navegador sin Hermes.

`notebook_export` con `trip` hace el libro de un viaje: las páginas que tenga y, en los demás días, lo que se dejó y las reservas, compuestas al vuelo y sin guardarlas.

## Los datos

Están en `data/journal/`: `journal.db` con las notas y las páginas, y `media/` con los originales tal como llegaron. Para tener una copia, para Hermes y copia esa carpeta. `cache/` e `incoming/` se rehacen solas.

Desde una terminal, `python -m hermes_hoard.journal check` comprueba la base y que cada archivo está entero.
