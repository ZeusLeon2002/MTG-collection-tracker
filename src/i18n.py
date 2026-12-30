"""Small shared Spanish/English UI translation layer."""
from __future__ import annotations

import re

from PySide6.QtWidgets import (QComboBox, QMenu, QTabWidget, QTableWidget, QTreeWidget,
                               QMessageBox, QWidget, QWizardPage)
from PySide6.QtCore import Qt

LANGUAGE = "en"

EN_ES = {'Import collection': 'Importar colección',
 'Initial setup': 'Configuración inicial',
 'Language': 'Idioma',
 'Choose the application language. You can change it later in Settings.': 'Elige el idioma de la '
                                                                          'aplicación. Puedes cambiarlo '
                                                                          'después en Ajustes.',
 'Scanner images': 'Imágenes del escáner',
 'The card catalog stays complete. Choose which images to keep here.': 'El catálogo de cartas se '
                                                                       'conserva completo. Aquí eliges '
                                                                       'qué imágenes guardar.',
 'Download images for the selected languages now': 'Descargar ahora las imágenes de los idiomas '
                                                   'elegidos',
 'Improves visual recognition offline; it uses more storage and may take a while.': 'Mejora el '
                                                                                    'reconocimiento '
                                                                                    'visual sin red; '
                                                                                    'ocupa más espacio '
                                                                                    'y puede tardar.',
 'Download images when I open each card': 'Descargarlas cuando abra cada carta',
 'Uses less storage and bandwidth at first; the scanner will have fewer local images.': 'Usa menos '
                                                                                        'espacio y red '
                                                                                        'al principio; '
                                                                                        'el escáner '
                                                                                        'tendrá menos '
                                                                                        'imágenes '
                                                                                        'locales.',
 'Ask before a bulk download': 'Preguntarme antes de una descarga masiva',
 'The app will estimate the size and wait for your choice.': 'La aplicación calculará el tamaño y '
                                                             'esperará mi decisión.',
 'Languages included in image downloads:': 'Idiomas incluidos al descargar imágenes:',
 'Preferences': 'Preferencias',
 'You can change these options later in Settings.': 'Estas opciones se pueden cambiar después desde '
                                                    'Ajustes.',
 'Theme': 'Tema',
 'Dark theme': 'Tema oscuro',
 'Light theme': 'Tema claro',
 'Stabilize camera recognition': 'Estabilizar la lectura de la cámara',
 'Combines consecutive frames to reduce motion errors.': 'Combina fotogramas consecutivos para reducir '
                                                         'errores por movimiento.',
 'Preparing the application': 'Preparando la aplicación',
 'Preparation will begin when you reach this step.': 'La preparación comenzará al llegar a este paso.',
 'Starting setup tasks…': 'Iniciando tareas de preparación…',
 'Setup complete.': 'Configuración lista.',
 'Setup finished with warnings.': 'La preparación terminó con avisos.',
 'The catalog, images, and local index are ready.': 'El catálogo, las imágenes y el índice local están '
                                                    'listos.',
 'Checking the local catalog…': 'Revisando el catálogo local…',
 'Card catalog ready to sync…': 'Catálogo de cartas listo para sincronizar…',
 'Syncing the local catalog…': 'Sincronizando el catálogo local…',
 'Local catalog ready.': 'Catálogo local preparado.',
 'Downloading selected images…': 'Descargando las imágenes seleccionadas…',
 'Downloading images': 'Descargando imágenes',
 'The image download did not finish completely.': 'La descarga de imágenes no terminó por completo.',
 'The selected images are already cached.': 'Las imágenes seleccionadas ya están guardadas.',
 'Bulk image download was skipped.': 'Se omitió la descarga masiva de imágenes.',
 'Setup finished.': 'Preparación terminada.',
 'Could not download the Scryfall catalog': 'No se pudo descargar el catálogo de Scryfall',
 'Could not check for a catalog update': 'No se pudo comprobar si hay una actualización del catálogo',
 'Scan cards': 'Escanear cartas',
 'Select the Tesseract executable': 'Seleccionar ejecutable de Tesseract',
 'Continue': 'Continuar',
 'Back': 'Atrás',
 'Next': 'Siguiente',
 'Finish': 'Acabado',
 'Appearance': 'Apariencia',
 'Scanner and images': 'Escáner e imágenes',
 'Choose how you want the interface to look.': 'Elige cómo quieres que se vea la interfaz.',
 'Appearance only changes the interface colors; it does not affect cards or images.': 'La apariencia '
                                                                                      'solo cambia los '
                                                                                      'colores de la '
                                                                                      'interfaz; no '
                                                                                      'afecta a las '
                                                                                      'cartas ni a las '
                                                                                      'imágenes.',
 'The scanner compares local images with the card shown by the camera. More languages use more storage and time.': 'El '
                                                                                                                   'escáner '
                                                                                                                   'compara '
                                                                                                                   'las '
                                                                                                                   'imágenes '
                                                                                                                   'locales '
                                                                                                                   'con '
                                                                                                                   'la '
                                                                                                                   'carta '
                                                                                                                   'que '
                                                                                                                   've '
                                                                                                                   'la '
                                                                                                                   'cámara. '
                                                                                                                   'Descargar '
                                                                                                                   'más '
                                                                                                                   'idiomas '
                                                                                                                   'ocupa '
                                                                                                                   'más '
                                                                                                                   'espacio '
                                                                                                                   'y '
                                                                                                                   'tiempo.',
 'Stores thumbnails locally so the scanner can compare them without downloading them again.': 'Guarda '
                                                                                              'las '
                                                                                              'miniaturas '
                                                                                              'localmente '
                                                                                              'para que '
                                                                                              'el '
                                                                                              'escáner '
                                                                                              'pueda '
                                                                                              'compararlas '
                                                                                              'sin '
                                                                                              'volver a '
                                                                                              'descargarlas.',
 'Saves storage at first; cards not yet cached will need a connection when opened.': 'Ahorra espacio '
                                                                                     'inicial; las '
                                                                                     'cartas que aún no '
                                                                                     'estén guardadas '
                                                                                     'necesitarán '
                                                                                     'conexión al '
                                                                                     'abrirse.',
 'Does not download images during setup. You can review the size before starting a bulk download.': 'No '
                                                                                                    'descarga '
                                                                                                    'imágenes '
                                                                                                    'durante '
                                                                                                    'la '
                                                                                                    'configuración. '
                                                                                                    'Podrás '
                                                                                                    'revisar '
                                                                                                    'el '
                                                                                                    'tamaño '
                                                                                                    'antes '
                                                                                                    'de '
                                                                                                    'iniciar '
                                                                                                    'una '
                                                                                                    'descarga '
                                                                                                    'masiva.',
 'The data catalog includes every card even if you do not save its images.': 'El catálogo de datos '
                                                                             'incluye todas las cartas '
                                                                             'aunque no guardes sus '
                                                                             'imágenes.',
 'Stabilization combines frames to reduce errors when the camera moves. Confirmation may take slightly longer.': 'La '
                                                                                                                 'estabilización '
                                                                                                                 'combina '
                                                                                                                 'fotogramas '
                                                                                                                 'para '
                                                                                                                 'reducir '
                                                                                                                 'errores '
                                                                                                                 'si '
                                                                                                                 'mueves '
                                                                                                                 'la '
                                                                                                                 'cámara. '
                                                                                                                 'Puede '
                                                                                                                 'tardar '
                                                                                                                 'un '
                                                                                                                 'poco '
                                                                                                                 'más '
                                                                                                                 'en '
                                                                                                                 'confirmar.',
 'Combines consecutive frames to reduce motion errors; recognition may take slightly longer.': 'Combina '
                                                                                               'fotogramas '
                                                                                               'consecutivos '
                                                                                               'para '
                                                                                               'reducir '
                                                                                               'errores '
                                                                                               'por '
                                                                                               'movimiento; '
                                                                                               'la '
                                                                                               'lectura '
                                                                                               'puede '
                                                                                               'tardar '
                                                                                               'un poco '
                                                                                               'más.',
 'Quantity': 'Cantidad',
 ' images': ' imágenes',
 'Import a collection or deck': 'Importar colección o mazo',
 'What would you like to import?': '¿Qué quieres importar?',
 'File': 'Archivo',
 'Export collection': 'Exportar colección',
 'Copy or save your collection.': 'Copiar o guardar tu inventario.',
 'Copy or save the deck list.': 'Copia o guarda la lista del mazo.',
 'List copied to clipboard.': 'Lista copiada al portapapeles.',
 'Could not export': 'No se pudo exportar',
 'Unsupported file type': 'Tipo de archivo no compatible',
 'Clear entire collection…': 'Eliminar inventario completo…',
 'Correct printing…': 'Corregir impresión…',
 'Correct inventory printing': 'Corregir impresión del inventario',
 'Search for and select the correct printing. Quantity and finish will be preserved.': 'Busca y '
                                                                                       'selecciona la '
                                                                                       'impresión '
                                                                                       'correcta. Se '
                                                                                       'conservarán '
                                                                                       'cantidad y '
                                                                                       'acabado.',
 'Card name…': 'Nombre de la carta…',
 'Use printing': 'Usar impresión',
 'Enter a name to search the catalog.': 'Escribe un nombre para buscar en el catálogo.',
 'No printings found.': 'No se encontraron impresiones.',
 'printings found': 'impresiones encontradas',
 'Clear the entire collection': 'Eliminar todo el inventario',
 'Collection': 'Colección',
 'Removed': 'Se eliminaron',
 'All physical copies will be removed from the collection. Cards assigned to decks will remain as gray proxies; decks will not be deleted. Continue?': 'Se '
                                                                                                                                                       'eliminarán '
                                                                                                                                                       'todas '
                                                                                                                                                       'las '
                                                                                                                                                       'copias '
                                                                                                                                                       'físicas '
                                                                                                                                                       'del '
                                                                                                                                                       'inventario. '
                                                                                                                                                       'Las '
                                                                                                                                                       'cartas '
                                                                                                                                                       'asignadas '
                                                                                                                                                       'a '
                                                                                                                                                       'mazos '
                                                                                                                                                       'se '
                                                                                                                                                       'conservarán '
                                                                                                                                                       'como '
                                                                                                                                                       'ejemplos '
                                                                                                                                                       'grises; '
                                                                                                                                                       'los '
                                                                                                                                                       'mazos '
                                                                                                                                                       'no '
                                                                                                                                                       'se '
                                                                                                                                                       'borrarán. '
                                                                                                                                                       '¿Continuar?',
 'All physical copies will be removed from the collection. The downloaded card catalog and images will stay untouched. Cards assigned to decks will remain as gray proxies; decks will not be deleted. Continue?': 'Se eliminarán todas las copias físicas del inventario. El catálogo descargado y las imágenes se conservarán intactos. Las cartas asignadas a mazos seguirán como ejemplos grises; los mazos no se eliminarán. ¿Continuar?',
 'All collection copies were removed. Deck assignments are now proxies.': 'Se eliminaron todas las '
                                                                          'copias del inventario. Las '
                                                                          'asignaciones de mazos ahora '
                                                                          'son ejemplos.',
 'There are no collection copies to remove.': 'No hay copias en el inventario para eliminar.',
 'Replace with a compatible collection printing…': 'Cambiar carta por una impresión compatible del '
                                                   'inventario…',
 'There are no compatible unassigned copies in the collection.': 'No hay copias compatibles libres en '
                                                                 'el inventario.',
 'Deck printing replaced.': 'Impresión reemplazada en el mazo.',
 'Copies to replace': 'Copias a reemplazar',
 'Compatible printing': 'Impresión compatible',
 'Update card in decks': 'Actualizar carta en mazos',
 'copies are assigned to decks. They will also be changed to the selected printing. Continue?': 'copias '
                                                                                                'asignadas '
                                                                                                'a '
                                                                                                'mazos. '
                                                                                                'También '
                                                                                                'se '
                                                                                                'cambiarán '
                                                                                                'a la '
                                                                                                'impresión '
                                                                                                'seleccionada. '
                                                                                                '¿Continuar?',
 'Select a collection row.': 'Selecciona una línea de la colección.',
 'Could not correct the printing': 'No se pudo corregir la impresión',
 'Could not replace the printing': 'No se pudo cambiar la impresión',
 'Printing corrected for': 'Impresión corregida en',
 ' collection copies. Deck assignments are now proxies.': ' copias del inventario. Las asignaciones de '
                                                          'mazos ahora son ejemplos.',
 'Select or drag a file here': 'Selecciona o arrastra un archivo aquí',
 'TXT, JSON, MTG Collection Tracker, or MTG Arena': 'TXT, JSON, MTG Collection Tracker o MTG Arena',
 'Choose file…': 'Elegir archivo…',
 'Select a file to import': 'Seleccionar archivo para importar',
 'Supported files (*.txt *.json *.mtgcollection.json *.mtgdeck.json);;All files (*)': 'Archivos '
                                                                                      'compatibles '
                                                                                      '(*.txt *.json '
                                                                                      '*.mtgcollection.json '
                                                                                      '*.mtgdeck.json);;Todos '
                                                                                      '(*)',
 'Paste text': 'Pegar texto',
 'Paste a card list or content exported by the app here.': 'Pega aquí una lista de cartas o el '
                                                           'contenido exportado por la app.',
 'Example: 4 Lightning Bolt (M10) 146': 'Ejemplo: 4 Lightning Bolt (M10) 146',
 'Choose or drag a file before continuing': 'Elige o arrastra un archivo antes de continuar',
 'Import deck': 'Importar mazo',
 'Save export': 'Guardar exportación',
 'Preview': 'Vista previa',
 'Format': 'Formato',
 'Export deck': 'Exportar mazo',
 'Copy': 'Copiar',
 'Download…': 'Descargar…',
 'Plain text': 'Texto plano',
 'MTG Arena text': 'Texto MTG Arena',
 'App file': 'Archivo de la app',
 'Preserves foil finish and the exact printing.': 'Se conserva el acabado foil y la impresión exacta.',
 'Simple text format, useful for sharing a list.': 'Formato de texto sencillo, útil para compartir una '
                                                   'lista.',
 'MTG Arena format with a Deck header and set/collector number.': 'Formato MTG Arena con encabezado '
                                                                  'Deck y edición/número de '
                                                                  'coleccionista.',
 'App-only format; preserves finishes, printings, and other details.': 'Formato exclusivo de la app; '
                                                                       'conserva acabados, impresiones '
                                                                       'y otros detalles.',
 'Import text / MTG Arena': 'Importar texto / MTGA',
 'Import app file…': 'Importar archivo de la app…',
 'Export text…': 'Exportar texto…',
 'Export MTG Arena…': 'Exportar MTGA…',
 'Export app file…': 'Exportar archivo de la app…',
 'Import…': 'Importar…',
 'Export…': 'Exportar…',
 'Column': 'Columna',
 'View card full size': 'Ver carta ampliada',
 'Add one copy': 'Sumar una copia',
 'Remove one copy': 'Restar una copia',
 'Change finish…': 'Cambiar acabado…',
 'Add to a deck…': 'Añadir a un mazo…',
 'Delete…': 'Eliminar…',
 'Add to collection': 'Añadir a colección',
 'Open deck': 'Abrir mazo',
 'Edit deck': 'Editar mazo',
 'Downloading catalog images': 'Descargando imágenes del catálogo',
 'Checking catalog': 'Consultando catálogo',
 'Downloading catalog': 'Descargando catálogo',
 'Downloading image': 'Descargando imagen',
 'Checking Scryfall': 'Consultando Scryfall',
 'Downloading update': 'Descargando actualización',
 'cards': 'cartas',
 'new': 'nuevas',
 'cached': 'guardadas',
 'errors': 'errores',
 'skipped': 'omitidas',
 'Images:': 'Imágenes:',
 'Actions': 'Acciones',
 'Add': 'Añadir',
 'Move from another deck': 'Mover desde otro mazo',
 'Add proxies': 'Añadir ejemplos',
 'Commander\n1x Card name (SET) 123\n\nDeck\n4 Card name': 'Comandante\n'
                                                           '1x Nombre de carta (SET) 123\n'
                                                           '\n'
                                                           'Mazo\n'
                                                           '4 Nombre de carta',
 'Deck\n4 Lightning Bolt (M10) 146': 'Mazo\n4 Lightning Bolt (M10) 146',
 'Updates': 'Actualizaciones',
 'You already have version': 'Ya tienes la versión',
 'Version available': 'Está disponible la versión',
 'Your version is': 'Tu versión es',
 'Download update': 'Descargar actualización',
 'Open download page': 'Abrir página de descarga',
 'Skip this version': 'Omitir esta versión',
 'Later': 'Más tarde',
 'Verified update': 'Actualización verificada',
 'Open the package with your system software manager to install it.': 'Abre el paquete con el gestor de '
                                                                      'software de tu sistema para '
                                                                      'instalarlo.',
 'The update is ready. The app will close to install it and reopen afterward. Your collection and decks will be kept. Linux may request system authorization. Continue?': 'La '
                                                                                                                                                                          'actualización '
                                                                                                                                                                          'está '
                                                                                                                                                                          'lista. '
                                                                                                                                                                          'La '
                                                                                                                                                                          'aplicación '
                                                                                                                                                                          'se '
                                                                                                                                                                          'cerrará '
                                                                                                                                                                          'para '
                                                                                                                                                                          'instalarla '
                                                                                                                                                                          'y '
                                                                                                                                                                          'volverá '
                                                                                                                                                                          'a '
                                                                                                                                                                          'abrirse. '
                                                                                                                                                                          'Tu '
                                                                                                                                                                          'inventario '
                                                                                                                                                                          'y '
                                                                                                                                                                          'tus '
                                                                                                                                                                          'mazos '
                                                                                                                                                                          'se '
                                                                                                                                                                          'conservarán. '
                                                                                                                                                                          'En '
                                                                                                                                                                          'Linux '
                                                                                                                                                                          'puede '
                                                                                                                                                                          'solicitarse '
                                                                                                                                                                          'autorización '
                                                                                                                                                                          'del '
                                                                                                                                                                          'sistema. '
                                                                                                                                                                          '¿Continuar?',
 'Could not start installation': 'No se pudo iniciar la instalación',
 'Could not install update': 'No se pudo instalar la actualización',
 'Authorizing and installing update…': 'Autorizando e instalando la actualización…',
 'No compatible installer was found.': 'No se encontró un instalador compatible.',
 'apt and a polkit authorization agent are required.': 'Se necesitan apt y un agente de autorización de '
                                                       'polkit.',
 'The previous app is still open. Try again.': 'La aplicación anterior sigue abierta. Inténtalo de '
                                               'nuevo.',
 'pkexec was not found.': 'No se encontró pkexec.',
 'Installation was canceled or the package manager reported an error.': 'La instalación se canceló o el '
                                                                        'gestor de paquetes informó un '
                                                                        'error.',
 'Foil brightness': 'Brillo Foil',
 'Intensity (0–100)': 'Intensidad (0–100)',
 'How many copies of ': '¿Cuántas copias de ',
 ' will change from ': ' pasarán de ',
 'Change finish': 'Cambiar acabado',
 'Add to deck': 'Añadir a mazo',
 'Destination deck': 'Mazo de destino',
 'Deck section': 'Sección del mazo',
 'Source': 'Origen',
 'Source deck': 'Mazo de origen',
 'Move copies': 'Mover copias',
 'Copies to move': 'Copias a trasladar',
 'Remove': 'Quitar',
 'Copies to remove': 'Copias a quitar',
 'Move': 'Mover',
 'Destination section': 'Sección de destino',
 'Open list': 'Abrir lista',
 'Import app file': 'Importar archivo de la app',
 'Export app file': 'Exportar archivo de la app',
 'Text (*.txt);;All (*)': 'Texto (*.txt);;Todos (*)',
 'Decks (*.txt *.json);;All (*)': 'Mazos (*.txt *.json);;Todos (*)',
 'MTG collection (*.mtgcollection.json);;JSON (*.json);;All (*)': 'Colección MTG '
                                                                  '(*.mtgcollection.json);;JSON '
                                                                  '(*.json);;Todos (*)',
 'MTG collection (*.mtgcollection.json);;JSON (*.json)': 'Colección MTG (*.mtgcollection.json);;JSON '
                                                         '(*.json)',
 'MTG Arena text (*.txt);;App deck (*.mtgdeck.json)': 'Texto MTG Arena (*.txt);;Mazo de la app '
                                                      '(*.mtgdeck.json)',
 'Executables (tesseract*);;All (*)': 'Ejecutables (tesseract*);;Todos (*)',
 'Preparing the local catalog index…': 'Preparando el índice local del catálogo…',
 'downloaded': 'descargadas',
 'Preparing visual index…': 'Preparando índice visual…',
 'Indexing local images…': 'Indexando imágenes locales…',
 'Visual index ready.': 'Índice visual listo.',
 'Recognition is active.': 'Reconocimiento activo.',
 'canceled': 'cancelada',
 'paused because the connection was lost': 'pausada por falta de conexión',
 'stopped due to a Scryfall restriction; wait before resuming': 'detenida por restricción de Scryfall; '
                                                                'espera antes de reanudar',
 ' ×': ' ×',
 'Copies reserved': 'Copias reservadas',
 'Paste a text list or an MTG Arena list.': 'Pega una lista de texto o de MTG Arena.',
 'Deck': 'Mazo',
 'Open file…': 'Abrir archivo…',
 'Import': 'Importar',
 'MTG Card Collection Tracker': 'Inventario de cartas MTG',
 'Scan a card…': 'Escanear carta…',
 'Settings': 'Ajustes',
 'Check for app updates · v{version}…': 'Buscar actualización de la app · v{version}…',
 'Update catalog': 'Actualizar catálogo',
 'Toggle light / dark theme': 'Cambiar tema claro / oscuro',
 'Images': 'Imágenes',
 'Ask on startup': 'Preguntar al iniciar',
 'Download all automatically': 'Descargar todas automáticamente',
 'Only when viewed': 'Solo al verlas',
 'Download all images…': 'Descargar todas las imágenes…',
 'Bulk download languages…': 'Idiomas de descarga masiva…',
 'Choose languages…': 'Elegir idiomas…',
 'Languages to download': 'Idiomas para descargar',
 'Download languages': 'Idiomas de descarga',
 'Select the languages whose images you want included in the bulk download.\nThe rest will download when you open those cards.': 'Selecciona '
                                                                                                                                 'los '
                                                                                                                                 'idiomas '
                                                                                                                                 'cuyas '
                                                                                                                                 'imágenes '
                                                                                                                                 'quieres '
                                                                                                                                 'incluir '
                                                                                                                                 'en '
                                                                                                                                 'la '
                                                                                                                                 'descarga '
                                                                                                                                 'masiva.\n'
                                                                                                                                 'El '
                                                                                                                                 'resto '
                                                                                                                                 'se '
                                                                                                                                 'descargará '
                                                                                                                                 'al '
                                                                                                                                 'abrir '
                                                                                                                                 'esas '
                                                                                                                                 'cartas.',
 'Select at least one language.': 'Selecciona al menos un idioma.',
 'Save': 'Guardar',
 'Download the card catalog first.': 'Primero descarga el catálogo de cartas.',
 'Bulk download languages saved: ': 'Idiomas de descarga masiva guardados: ',
 'The bulk download includes only the selected languages: ': 'La descarga masiva incluye solo los '
                                                             'idiomas seleccionados: ',
 'Other images download when you open those cards.': 'Las demás imágenes se descargan al abrir esas '
                                                     'cartas.',
 'The catalog has no printings in the selected languages. Choose other languages in Settings.': 'El '
                                                                                                'catálogo '
                                                                                                'no '
                                                                                                'contiene '
                                                                                                'impresiones '
                                                                                                'en los '
                                                                                                'idiomas '
                                                                                                'seleccionados. '
                                                                                                'Elige '
                                                                                                'otros '
                                                                                                'idiomas '
                                                                                                'en '
                                                                                                'Ajustes.',
 'Arabic': 'Árabe',
 'German': 'Alemán',
 'Dwarvish': 'Enano',
 'English': 'Inglés',
 'French': 'Francés',
 'Ancient Greek': 'Griego antiguo',
 'Hebrew': 'Hebreo',
 'Italian': 'Italiano',
 'Japanese': 'Japonés',
 'Korean': 'Coreano',
 'Latin': 'Latín',
 'Phyrexian': 'Fírexiano',
 'Portuguese': 'Portugués',
 'Russian': 'Ruso',
 'Sanskrit': 'Sánscrito',
 'Simplified Chinese': 'Chino simplificado',
 'Traditional Chinese': 'Chino tradicional',
 'Foil effect intensity…': 'Intensidad del brillo Foil…',
 'Ask if the catalog is missing': 'Preguntar si falta el catálogo',
 'Spanish': 'Español',
 'Scryfall is offline. Your collection and saved images are still available.': 'Sin conexión con '
                                                                               'Scryfall. El inventario '
                                                                               'y las imágenes '
                                                                               'guardadas siguen '
                                                                               'disponibles.',
 'Retry connection': 'Reintentar conexión',
 'Search': 'Buscar',
 'Load more printings': 'Cargar más impresiones',
 'Catalog': 'Catálogo',
 'My collection': 'Mi colección',
 'Decks': 'Mazos',
 'Cancel download': 'Cancelar descarga',
 'Cancel update': 'Cancelar actualización',
 'Ready': 'Listo',
 'Enter a search or choose a filter.': 'Escribe una búsqueda o selecciona un filtro.',
 ' printings loaded': ' impresiones cargadas',
 ' · more available': ' · hay más',
 ' copies': ' copias',
 ' without a price': ' sin precio',
 'Could not connect': 'No se pudo conectar',
 'Connection to Scryfall restored.': 'Conexión con Scryfall restablecida.',
 'Could not estimate the download': 'No se pudo estimar la descarga',
 'Catalog preparation failed': 'Error al preparar catálogo',
 'No catalog is available. You can download it using Update catalog.': 'Sin catálogo. Puedes '
                                                                       'descargarlo desde Actualizar '
                                                                       'catálogo.',
 'Catalog missing': 'Falta el catálogo',
 'Download the Scryfall catalog?': '¿Descargar el catálogo de Scryfall?',
 'Catalog update failed': 'No se pudo actualizar el catálogo',
 'Catalog updated': 'Catálogo actualizado',
 'Catalog is up to date': 'Catálogo al día',
 'Image download failed': 'Error en descarga de imágenes',
 'Image preference saved.': 'Preferencia de imágenes guardada.',
 'Images and recognition': 'Imágenes y reconocimiento',
 'Card images': 'Imágenes de cartas',
 'Saved images can improve matching accuracy when the webcam cannot read the card name. Speed may vary, and heavy blur limits results. Editions with the same art may still require the set code and collector number. The visual index is prepared while the scanner is open.': 'Las '
                                                                                                                                                                                                                                                                                 'imágenes '
                                                                                                                                                                                                                                                                                 'guardadas '
                                                                                                                                                                                                                                                                                 'pueden '
                                                                                                                                                                                                                                                                                 'mejorar '
                                                                                                                                                                                                                                                                                 'la '
                                                                                                                                                                                                                                                                                 'precisión '
                                                                                                                                                                                                                                                                                 'al '
                                                                                                                                                                                                                                                                                 'comparar '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'arte '
                                                                                                                                                                                                                                                                                 'cuando '
                                                                                                                                                                                                                                                                                 'la '
                                                                                                                                                                                                                                                                                 'webcam '
                                                                                                                                                                                                                                                                                 'no '
                                                                                                                                                                                                                                                                                 'lee '
                                                                                                                                                                                                                                                                                 'bien '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'nombre. '
                                                                                                                                                                                                                                                                                 'La '
                                                                                                                                                                                                                                                                                 'velocidad '
                                                                                                                                                                                                                                                                                 'puede '
                                                                                                                                                                                                                                                                                 'variar '
                                                                                                                                                                                                                                                                                 'y '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'desenfoque '
                                                                                                                                                                                                                                                                                 'fuerte '
                                                                                                                                                                                                                                                                                 'limita '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'resultado. '
                                                                                                                                                                                                                                                                                 'Las '
                                                                                                                                                                                                                                                                                 'ediciones '
                                                                                                                                                                                                                                                                                 'con '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'mismo '
                                                                                                                                                                                                                                                                                 'arte '
                                                                                                                                                                                                                                                                                 'pueden '
                                                                                                                                                                                                                                                                                 'seguir '
                                                                                                                                                                                                                                                                                 'necesitando '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'código '
                                                                                                                                                                                                                                                                                 'y '
                                                                                                                                                                                                                                                                                 'número. '
                                                                                                                                                                                                                                                                                 'El '
                                                                                                                                                                                                                                                                                 'índice '
                                                                                                                                                                                                                                                                                 'visual '
                                                                                                                                                                                                                                                                                 'se '
                                                                                                                                                                                                                                                                                 'prepara '
                                                                                                                                                                                                                                                                                 'mientras '
                                                                                                                                                                                                                                                                                 'el '
                                                                                                                                                                                                                                                                                 'escáner '
                                                                                                                                                                                                                                                                                 'está '
                                                                                                                                                                                                                                                                                 'abierto.',
 'The bulk download includes printings in every catalog language. You can also download each image when viewing it.': 'La '
                                                                                                                      'descarga '
                                                                                                                      'masiva '
                                                                                                                      'incluye '
                                                                                                                      'impresiones '
                                                                                                                      'en '
                                                                                                                      'todos '
                                                                                                                      'los '
                                                                                                                      'idiomas '
                                                                                                                      'del '
                                                                                                                      'catálogo. '
                                                                                                                      'También '
                                                                                                                      'puedes '
                                                                                                                      'descargar '
                                                                                                                      'cada '
                                                                                                                      'imagen '
                                                                                                                      'al '
                                                                                                                      'verla.',
 'Images pending ·': 'Imágenes pendientes ·',
 'Estimated download ·': 'Descarga estimada ·',
 'as thumbnails. This may take a long time. The data catalog is downloaded separately.': 'en '
                                                                                         'miniaturas. '
                                                                                         'Puede tardar '
                                                                                         'mucho tiempo. '
                                                                                         'El catálogo '
                                                                                         'de datos se '
                                                                                         'descarga '
                                                                                         'aparte.',
 'An image download is already in progress.': 'Ya hay una descarga de imágenes en curso.',
 'Download and open': 'Descargar y abrir',
 'Download all': 'Descargar todas',
 'Open without downloading': 'Abrir sin descargar',
 'Not now': 'Ahora no',
 'Download the card catalog first to estimate the image download.': 'Primero descarga el catálogo de '
                                                                    'cartas para estimar las imágenes.',
 'Preparing image download…': 'Preparando descarga de imágenes…',
 'Canceling download…': 'Cancelando descarga…',
 'Select a card and an available finish.': 'Selecciona una carta y un acabado disponible.',
 'Card added to the collection.': 'Carta añadida a la colección.',
 'Quantity updated.': 'Cantidad actualizada.',
 'Finish changed for': 'Acabado cambiado en',
 'copies added.': 'copias añadidas.',
 'Imported file:': 'Archivo importado:',
 'The collection is empty.': 'La colección está vacía.',
 'Collection exported with finishes.': 'Colección exportada con sus acabados.',
 'List exported.': 'Lista exportada.',
 'MTG Arena combines finishes.': 'MTG Arena combina acabados.',
 'Finishing tasks before closing…': 'Terminando tareas antes de cerrar…',
 'Select a card': 'Selecciona una carta',
 'Loading image…': 'Cargando imagen…',
 'Image unavailable': 'Imagen no disponible',
 'Could not read the image.': 'No se pudo leer la imagen.',
 'Checking for a new app version…': 'Buscando una nueva versión de la aplicación…',
 'Update available': 'Actualización disponible',
 'Downloading and verifying update…': 'Descargando y verificando la actualización…',
 'Update downloaded and verified.': 'Actualización descargada y verificada.',
 'Update download canceled.': 'Descarga de actualización cancelada.',
 'Preparing local catalog…': 'Preparando catálogo local…',
 'Checking Scryfall catalog…': 'Comprobando catálogo en Scryfall…',
 'Indexing catalog…': 'Indexando catálogo…',
 'Preparing local visual index…': 'Preparando índice visual local…',
 'Local catalog': 'Catálogo local',
 'Paste or open a deck list': 'Pegar o abrir una lista de mazo',
 'Paste a deck list or open a text file. Quantities, sections, and printings will be detected.': 'Pega '
                                                                                                 'la '
                                                                                                 'lista '
                                                                                                 'del '
                                                                                                 'mazo '
                                                                                                 'o '
                                                                                                 'abre '
                                                                                                 'un '
                                                                                                 'archivo '
                                                                                                 'de '
                                                                                                 'texto. '
                                                                                                 'Se '
                                                                                                 'detectarán '
                                                                                                 'cantidades, '
                                                                                                 'secciones '
                                                                                                 'y '
                                                                                                 'ediciones.',
 'Commander': 'Comandante',
 'Card name': 'Nombre de carta',
 'New deck': 'Nuevo mazo',
 'Import deck…': 'Importar mazo…',
 'Filter decks by name or format…': 'Filtrar mazos por nombre o formato…',
 'Cards': 'Cartas',
 'Proxies': 'Ejemplos',
 'Value (USD)': 'Valor USD',
 'Add cards': 'Añadir cartas',
 'Card actions': 'Acciones de carta',
 'Set as commander': 'Establecer como comandante',
 'Move section…': 'Mover sección…',
 'Remove from deck…': 'Quitar del mazo…',
 'Card': 'Carta',
 'Set': 'Edición',
 'No.': 'N.º',
 'Available': 'Libres',
 'In decks': 'En mazos',
 'Copies': 'Copias',
 'Printing in your collection': 'Impresión de tu colección',
 'Card from list': 'Carta del archivo',
 'Choose printings from your collection': 'Elegir impresiones de tu colección',
 'Choose which available printing to use for each card. Copies reserved in other decks are not listed.': 'Selecciona '
                                                                                                         'qué '
                                                                                                         'impresión '
                                                                                                         'disponible '
                                                                                                         'usar '
                                                                                                         'para '
                                                                                                         'cada '
                                                                                                         'carta. '
                                                                                                         'Las '
                                                                                                         'copias '
                                                                                                         'ya '
                                                                                                         'reservadas '
                                                                                                         'en '
                                                                                                         'otros '
                                                                                                         'mazos '
                                                                                                         'no '
                                                                                                         'aparecen.',
 'Use these printings': 'Usar estas impresiones',
 'Deck details': 'Información del mazo',
 'Add cards to deck': 'Añadir cartas al mazo',
 'Search card, set, or number…': 'Buscar carta, edición o número…',
 'Search catalog': 'Buscar en catálogo',
    'Import collection…': 'Importar colección…',
 'View collection': 'Ver inventario',
 'Select a printing.': 'Selecciona una impresión.',
 'Filter deck cards…': 'Filtrar cartas del mazo…',
 'Section': 'Sección',
 'Status': 'Estado',
 'Not enough copies': 'Copias insuficientes',
 'Missing': 'Faltan',
 'free copies with finish': 'copias libres en acabado',
 'Camera': 'Cámara',
 'Device': 'Dispositivo',
 'Restart camera': 'Reiniciar cámara',
 'Configure OCR…': 'Configurar OCR…',
 'Stabilize recognition': 'Estabilizar lectura',
 'Combines aligned frames and prioritizes sharper frames.': 'Combina fotogramas alineados y prioriza '
                                                            'los más nítidos.',
 'Hold a full card in front of the camera.': 'Coloca una carta completa frente a la cámara.',
 'Scryfall is offline. Local scanning remains available with saved images.': 'Sin conexión con '
                                                                             'Scryfall. El escaneo '
                                                                             'local sigue disponible '
                                                                             'con las imágenes '
                                                                             'guardadas.',
 'Best match': 'Última coincidencia',
 'No matches': 'Sin coincidencias',
 'Name | set | number': 'Nombre | edición | número',
 'Search by name or enter name | set | number.': 'Puedes buscar por nombre o indicar nombre | edición | '
                                                 'número.',
 'View detection': 'Ver detección',
 'Add to pending': 'Añadir a pendientes',
 'Pending cards · review finish and quantity before saving': 'Cartas pendientes · revisa el acabado y '
                                                             'la cantidad antes de guardar',
 'Remove selected': 'Quitar seleccionadas',
 'Close': 'Cerrar',
 'Install the OpenCV dependencies to use the scanner.': 'Instala las dependencias de OpenCV para usar '
                                                        'el escáner.',
 'OCR is unavailable. The local visual index will be used; install Tesseract to identify printings.': 'Sin '
                                                                                                      'OCR. '
                                                                                                      'Se '
                                                                                                      'usará '
                                                                                                      'el '
                                                                                                      'índice '
                                                                                                      'visual '
                                                                                                      'local; '
                                                                                                      'instala '
                                                                                                      'Tesseract '
                                                                                                      'para '
                                                                                                      'identificar '
                                                                                                      'ediciones.',
 'Opening camera…': 'Abriendo cámara…',
 'Restarting camera…': 'Reiniciando cámara…',
 'Card detected. Keep it in focus.': 'Carta detectada. Mantén el enfoque.',
 'Loading…': 'Cargando…',
 'No cards matched that search.': 'No se encontraron cartas para esa búsqueda.',
 'Cards saved to the collection.': 'Cartas guardadas en el inventario.',
 'Full-screen view': 'Vista ampliada',
 'Show back': 'Mostrar el reverso',
 'Show front': 'Mostrar el frente',
 'Filters': 'Filtros',
 'Filters active': 'Filtros activos',
 'Code or name': 'Código o nombre',
 'Languages': 'Idiomas',
 'All languages': 'Todos los idiomas',
 'None': 'Ninguno',
 'No matches in the selected languages.': 'No hay coincidencias en los idiomas seleccionados.',
 'Clear filters': 'Limpiar filtros',
 'All': 'Todos',
 'White': 'Blanco',
 'Blue': 'Azul',
 'Black': 'Negro',
 'Red': 'Rojo',
 'Green': 'Verde',
 'Colorless': 'Incoloro',
 'Common': 'Común',
 'Uncommon': 'Infrecuente',
 'Rare': 'Rara',
 'Mythic': 'Mítica',
 'Special': 'Especial',
 'Unassigned': 'Sin asignar',
 'Assignment': 'Asignación',
 'Rarity': 'Rareza',
 'Color': 'Color',
 'Main': 'Principal',
 'Sideboard': 'Reserva',
 'Owned': 'Física',
 'Proxy': 'Ejemplo',
 'Validation': 'Validación',
 'No issues detected': 'Sin problemas detectados',
 'Rules data unavailable': 'Sin datos de reglas',
 'Check for app updates': 'Buscar actualización de la app',
 'Name': 'Nombre',
 'Notes': 'Notas',
 'Regular USD': 'USD normal',
 'Foil USD': 'USD foil',
 'Unit price': 'Precio unitario',
 'Imported deck': 'Mazo importado',
 'Copies in this view': 'Copias en esta vista',
 'No data': 'Sin datos',
 'Value': 'Valor',
 'Value unavailable': 'Valor sin datos',
 'These lines could not be imported': 'No se pudieron importar estas líneas',
 'Could not add': 'No se pudo añadir',
 'Could not save': 'No se pudo guardar',
 'Could not open': 'No se pudo abrir',
 'Could not open file': 'No se pudo abrir el archivo',
 'Could not change finish': 'No se pudo cambiar el acabado',
 'Finish unavailable': 'Acabado no disponible',
 'Delete deck': 'Eliminar mazo',
 'Delete row': 'Eliminar línea',
 'Import error': 'Error al importar',
 'Partial import': 'Importación parcial',
 'These lines could not be imported:': 'No se pudieron importar estas líneas:',
 'Delete the deck and release its copies?': '¿Eliminar el mazo y liberar sus copias?',
 'Create a deck in the Decks tab to add this card.': 'Crea un mazo en la pestaña Mazos para añadir esta '
                                                     'carta.',
 'No available card was found': 'No se encontró una carta disponible',
 'Printing': 'Impresión',
 'Printings': 'Impresiones',
 'Free copies': 'Copias libres',
 'Switch to': 'Cambiar a vista de',
 'list': 'lista',
 'grid': 'cuadrícula',
 'More ▾': 'Más ▾',
 '← Decks': '← Mazos',
 'Refresh rules': 'Actualizar reglas',
 'Could not refresh rules': 'No se pudieron actualizar las reglas',
 'Deck size is checked, but the event card pool is not verified.': 'El tamaño se comprueba, pero la '
                                                                   'aplicación no verifica el conjunto '
                                                                   'de cartas del evento.',
 'Main deck and command zone': 'Principal y zona de mando',
 'exact.': 'exactas.',
 'minimum.': 'mínimas.',
 'cards; maximum is': 'cartas; el máximo es',
 'This format has no command zone.': 'Este formato no tiene zona de mando.',
 'Choose a commander, or two if their abilities allow them to share the command zone.': 'Elige un '
                                                                                        'comandante, o '
                                                                                        'dos si sus '
                                                                                        'habilidades '
                                                                                        'permiten '
                                                                                        'compartir la '
                                                                                        'zona de mando.',
 'Brawl allows only one commander.': 'Brawl admite un solo comandante.',
 'Commanders cannot be validated: rules data is missing. Update the rules while online.': 'No se pueden '
                                                                                          'validar los '
                                                                                          'comandantes: '
                                                                                          'faltan datos '
                                                                                          'de reglas. '
                                                                                          'Actualiza '
                                                                                          'las reglas '
                                                                                          'con conexión '
                                                                                          'a internet.',
 'Missing rules data for': 'Faltan datos de reglas para',
 'Connect and update the rules.': 'Conéctate y actualiza las reglas.',
 'The chosen commander does not meet the type requirements.': 'El comandante elegido no cumple los '
                                                              'requisitos de tipo.',
 'The two cards are not a valid commander pair.': 'Las dos cartas no tienen una combinación de '
                                                  'comandante compatible.',
 'The deck contains proxy cards without an assigned physical copy.': 'El mazo contiene cartas de '
                                                                     'ejemplo sin copia física '
                                                                     'asignada.',
 'The card was not identified. Move it closer or use manual search.': 'No se identificó la carta. '
                                                                      'Acércala o usa la búsqueda '
                                                                      'manual.',
 'The image is not in the local catalog.': 'La imagen no pertenece al catálogo local.',
 'Visual match identified.': 'Coincidencia visual identificada.',
 'Visual match. Select the correct printing.': 'Coincidencia visual. Selecciona la impresión correcta.',
 'OpenCV is not installed.': 'OpenCV no está instalado.',
 'Printing identified.': 'Impresión identificada.',
 'Select the correct printing.': 'Selecciona la impresión correcta.',
 'No catalog matches found.': 'No hay coincidencias en el catálogo.',
 'Set and collector number identified.': 'Edición y número identificados.',
 'Could not update the visual index': 'No se pudo actualizar el índice visual',
 'Install OpenCV to use the camera.': 'Instala OpenCV para usar la cámara.',
 'Could not open the camera. Try another device or check its permissions.': 'No se pudo abrir la '
                                                                            'cámara. Prueba otro '
                                                                            'dispositivo o revisa sus '
                                                                            'permisos.',
 'The camera stopped sending frames.': 'La cámara dejó de enviar imágenes.',
 'Place a full card on a contrasting background.': 'Coloca una carta completa sobre un fondo '
                                                   'contrastante.',
 'Camera error': 'Error de cámara',
 'Recognition error': 'Error de reconocimiento',
 'Added to pending': 'Añadida a pendientes',
 'Loading local visual index…': 'Cargando índice visual local…',
 'Default': 'Predeterminado',
 'Pending cards': 'Cartas pendientes',
 'There are unsaved cards. Close and discard them?': 'Hay cartas sin guardar. ¿Cerrar y descartarlas?',
 'Unsupported file version': 'Versión de archivo no compatible',
 ': invalid format': ': formato inválido',
 ': invalid data': ': datos inválidos',
 ': printing or finish unavailable': ': impresión o acabado no disponible',
 'This database was created by a newer version. Open it with that version to avoid incompatible changes.': 'Esta '
                                                                                                           'base '
                                                                                                           'fue '
                                                                                                           'creada '
                                                                                                           'por '
                                                                                                           'una '
                                                                                                           'versión '
                                                                                                           'más '
                                                                                                           'reciente. '
                                                                                                           'Ábrela '
                                                                                                           'con '
                                                                                                           'esa '
                                                                                                           'versión '
                                                                                                           'para '
                                                                                                           'evitar '
                                                                                                           'cambios '
                                                                                                           'incompatibles.',
 'Invalid finish': 'Acabado inválido',
 'The card is no longer in the catalog': 'La carta ya no está en el catálogo',
 'Some copies are reserved in decks. Free them first.': 'Hay copias reservadas en mazos. Libéralas '
                                                        'primero.',
 'Invalid finishes': 'Acabados inválidos',
 'The selected printing was not found': 'No se encontró la impresión seleccionada',
 'The new finish is unavailable for that printing': 'El nuevo acabado no está disponible para esa '
                                                    'impresión',
 'The collection row no longer exists': 'La línea de inventario ya no existe',
 'Catalog not found: ': 'No se encontró el catálogo: ',
 'The CSV is missing expected Scryfall catalog columns': 'El CSV no tiene las columnas esperadas del '
                                                         'catálogo Scryfall',
 'This printing is unavailable in the ': 'Esta impresión no está disponible en acabado ',
 'The new finish is unavailable for this printing': 'El nuevo acabado no está disponible para esta '
                                                    'impresión',
 'A card, quantity, or finish is invalid.': 'Una carta, cantidad o acabado no es válido.',
 'Invalid name or format': 'Nombre o formato inválido',
 'Invalid finish or quantity': 'Acabado o cantidad inválidos',
 'Choose another printing to make this change': 'Elige otra impresión para hacer el cambio',
 'One of the printings was not found': 'No se encontró una de las impresiones',
 'The selected printing is not compatible with this card': 'La impresión seleccionada no es compatible '
                                                           'con esta carta',
 'That finish is unavailable for the selected printing': 'Ese acabado no está disponible para la '
                                                         'impresión seleccionada',
 'Invalid transfer': 'Traslado inválido',
 'Deck or printing does not exist': 'Mazo o impresión inexistente',
 'Invalid finish, section, or quantity': 'Acabado, sección o cantidad inválidos',
 'Invalid quantity': 'Cantidad inválida',
 'Invalid section': 'Sección inválida',
 'The deck row changed while it was open': 'La línea del mazo cambió mientras estaba abierta',
 'The copy is no longer available in the source deck': 'La copia ya no está disponible en el mazo de '
                                                       'origen',
 'Finish unavailable for this printing': 'Acabado no disponible para esta impresión',
 'Invalid identifier': 'Identificador inválido',
 'Invalid entry': 'Entrada inválida',
 ' copies; maximum ': ' copias; máximo ',
 ' minimum.': ' mínimas.',
 'Move section': 'Mover sección',
 'Export saved:': 'Exportación guardada:',
 'Invalid card list': 'Lista de cartas inválida',
 'No cards were found in the list. Use one card per line, with or without a quantity.': 'No encontré '
                                                                                        'cartas en la '
                                                                                        'lista. Usa una '
                                                                                        'carta por '
                                                                                        'línea, con o '
                                                                                        'sin cantidad.',
 'The selected copies will be removed from their source decks. Continue?': 'Se retirarán las copias '
                                                                           'seleccionadas de sus mazos '
                                                                           'de origen. ¿Continuar?',
 'Add {count} proxies for the remaining copies?': '¿Añadir {count} ejemplos para las copias restantes?',
 'Added {count} copies. Lines not imported:\n{details}': 'Se añadieron {count} copias. Líneas sin '
                                                         'importar:\n'
                                                         '{details}',
 'Added {count} copies.': 'Se añadieron {count} copias.',
 'Scryfall rate limited requests (HTTP ': 'Scryfall restringió las peticiones (HTTP ',
 'Scryfall does not provide the requested image size': 'Scryfall no dispone del tamaño solicitado',
 'Image unavailable for this printing': 'Imagen no disponible para esta impresión',
 'Image exceeds the 5 MB limit': 'La imagen excede el límite de 5 MB',
 'Scryfall returned an unexpected bulk download URL': 'Scryfall devolvió una dirección de descarga '
                                                      'masiva inesperada',
 'Scryfall returned an unexpected bulk URL': 'Scryfall devolvió una URL de bulk inesperada',
 'Scryfall returned an empty catalog': 'Scryfall devolvió un catálogo vacío',
 'Scryfall is offline. You can continue using saved data and images.': 'No hay conexión con Scryfall. '
                                                                       'Puedes seguir usando los datos '
                                                                       'e imágenes guardados.',
 ' possible printings. Use manual search to narrow it down.': ' impresiones posibles. Usa la búsqueda '
                                                              'manual para precisar.',
 'OpenCV is not installed': 'OpenCV no está instalado',
 'Blurry image. Hold the card still and wait for focus.': 'Imagen borrosa. Mantén la carta quieta y '
                                                          'espera el enfoque.',
 'There is too much light. Reduce direct lighting.': 'Hay demasiada luz. Reduce la iluminación directa.',
 'Name, set, or collector number…': 'Nombre, edición o número…',
 'Filter collection…': 'Filtrar colección…',
 'Preparing the local visual index…': 'Preparando el índice visual local…',
 'Download the catalog first.': 'Primero descarga el catálogo.',
 'This printing does not come in that finish.': 'Esta impresión no ofrece ese acabado.',
 'Remove all copies of ': '¿Eliminar todas las copias de ',
 ' more': ' más',
 'Added ': 'Se añadieron ',
 ' copies. Lines not imported:\n': ' copias. Líneas sin importar:\n',
 '{format} import: {count} copies added.': 'Importación {format}: {count} copias añadidas.',
 '{count} unassigned copies are missing. Add them as gray proxies? Choose No to skip them.': 'Faltan '
                                                                                             '{count} '
                                                                                             'copias '
                                                                                             'libres. '
                                                                                             '¿Añadirlas '
                                                                                             'como '
                                                                                             'ejemplos '
                                                                                             'grises? '
                                                                                             'Si eliges '
                                                                                             'No se '
                                                                                             'omiten.',
 '{count} copies are assigned to decks. They will also be changed to the selected printing. Continue?': 'Hay '
                                                                                                        '{count} '
                                                                                                        'copias '
                                                                                                        'asignadas '
                                                                                                        'a '
                                                                                                        'mazos. '
                                                                                                        'También '
                                                                                                        'se '
                                                                                                        'cambiarán '
                                                                                                        'a '
                                                                                                        'la '
                                                                                                        'impresión '
                                                                                                        'seleccionada. '
                                                                                                        '¿Continuar?',
 'Removed {count} collection copies. Deck assignments are now proxies.': 'Se eliminaron {count} copias '
                                                                         'del inventario. Las '
                                                                         'asignaciones de mazos ahora '
                                                                         'son ejemplos.',
 'Printing corrected for {count} copies.': 'Impresión corregida en {count} copias.',
 'Update': 'Actualización',
 'Invalid version format.': 'Formato de versión no válido.',
 'Verification information is invalid.': 'La información de verificación no es válida.',
 'Installer size does not match.': 'El tamaño del instalador no coincide.',
 'Installer failed SHA-256 verification.': 'El instalador no supera la verificación SHA-256.',
 'No public releases are available yet.': 'Aún no hay versiones públicas disponibles.',
 'GitHub has rate limited requests. Try again later.': 'GitHub ha limitado las consultas. Inténtalo más '
                                                       'tarde.',
 'Scryfall rate limited requests (HTTP {status}). Wait at least {seconds} seconds before retrying.': 'Scryfall limitó las consultas (HTTP {status}). Espera al menos {seconds} segundos antes de reintentar.',
 'Download exceeds the expected size.': 'La descarga excede el tamaño esperado.',
 '{downloaded} new · {skipped} cached · {failed} errors': '{downloaded} nuevas · {skipped} guardadas · {failed} errores',
 'Visual index ready.': 'Índice visual listo.',
 'There are {count} possible printings. Use manual search to narrow it down.': 'Hay {count} impresiones '
                                                                               'posibles. Usa la '
                                                                               'búsqueda manual para '
                                                                               'precisar.',
 '{count} unassigned copies are missing with the {finish} finish.': 'Faltan {count} copias libres en '
                                                                    'acabado {finish}.',
 'Finish setup': 'Finalizar',
 'Available copies: {count}.': 'Copias disponibles: {count}.',
 ' Reserved in {decks}.': ' Reservadas en {decks}.',
 '{count} available': '{count} disponibles',
 'Filters active': 'Filtros activos',
 'Filters': 'Filtros',
 'Show front': 'Mostrar el frente',
 'Show back': 'Mostrar el reverso',
 'Switch to list': 'Cambiar a vista de lista',
 'Switch to grid': 'Cambiar a vista de cuadrícula',
 'Setup finished with warnings.': 'La preparación terminó con avisos.',
 'Setup complete.': 'Preparación completa.'}

EN_ES.update({
    'Starting application…': 'Iniciando la aplicación…',
    'Opening local collection…': 'Abriendo la colección local…',
    'Loading saved preferences…': 'Cargando las preferencias guardadas…',
    'Preparing the interface…': 'Preparando la interfaz…',
    'Finishing startup…': 'Finalizando el inicio…',
    'Ready': 'Lista',
    'Active': 'Activo',
    'Disabled': 'Desactivado',
    'Activate deck': 'Activar mazo',
    'Deactivate deck': 'Desactivar mazo',
    'Keep physical cards and deactivate this deck': 'Conservar las cartas físicas y desactivar este mazo',
    'Add missing cards as proxies': 'Añadir las cartas faltantes como ejemplos',
    'Skip missing cards': 'Omitir las cartas faltantes',
    'Keep physical cards': 'Conservar las cartas físicas',
    'Keep these physical cards in the imported deck and mark it disabled?': '¿Conservar estas cartas físicas en el mazo importado y dejarlo desactivado?',
    '{count} unassigned copies are missing.': 'Faltan {count} copias libres.',
    'This releases its physical cards so active decks can use them. The deck list will be kept.': 'Esto libera sus cartas físicas para que las usen otros mazos activos. Se conservará la lista del mazo.',
    'The collection does not contain enough physical copies for this deck:': 'La colección no tiene suficientes copias físicas para este mazo:',
    'These active decks use printings required by this deck:': 'Estos mazos activos usan impresiones que necesita este mazo:',
    'To activate this deck, all listed decks will be deactivated. Continue?': 'Para activar este mazo, se desactivarán todos los mazos de la lista. ¿Continuar?',
    'Cannot activate deck': 'No se puede activar el mazo',
    'The inactive deck requests more physical copies than exist in the collection.': 'El mazo desactivado solicita más copias físicas de las que existen en la colección.',
    'The collection does not contain enough physical copies to keep this deck entry.': 'La colección no tiene suficientes copias físicas para conservar esta carta en el mazo.',
    'Invalid deck card request.': 'La solicitud de carta para el mazo no es válida.',
    'Filter this set…': 'Filtrar esta edición…',
    'Name A–Z': 'Nombre A–Z',
    'Name Z–A': 'Nombre Z–A',
    'Collector number': 'Número de coleccionista',
    'Color identity': 'Identidad de color',
    'Sort by': 'Ordenar por',
    'Owned first': 'Primero las que tienes',
    'Missing first': 'Primero las faltantes',
    'Market price: low to high': 'Precio de mercado: menor a mayor',
    'Market price: high to low': 'Precio de mercado: mayor a menor',
    'Ownership': 'Posesión',
    'All cards': 'Todas las cartas',
    'Download the card catalog to track set completion.': 'Descarga el catálogo de cartas para ver el progreso de las ediciones.',
    'No card sets are available': 'No hay ediciones disponibles',
    'Update the catalog, then reopen collection progress.': 'Actualiza el catálogo y vuelve a abrir el progreso de colección.',
    'This set has no catalog entries': 'Esta edición no tiene cartas en el catálogo',
    'Choose another set from the catalog.': 'Elige otra edición del catálogo.',
    'Try removing a filter or choosing another set.': 'Prueba quitando un filtro o eligiendo otra edición.',
    'Missing from collection': 'No está en la colección',
    'Owned copies: {count}': 'Copias que tienes: {count}',
    'Owned ×{count}': 'Tienes ×{count}',
    'Finishes owned: {owned} of {total} visible ({percent:.1f}%).': 'Acabados que tienes: {owned} de {total} visibles ({percent:.1f}%).',
    'Missing {finish} copy': 'Falta la copia {finish}',
    'Search the card catalog': 'Busca en el catálogo de cartas',
    'Search by card name, set, or collector number to see individual printings.': 'Busca por nombre, edición o número de coleccionista para ver cada impresión.',
    'No matching printings': 'No hay impresiones que coincidan',
    'Try a different name or remove one or more filters.': 'Prueba otro nombre o quita uno o más filtros.',
    'Your collection is empty': 'Tu colección está vacía',
    'Search the catalog, scan a card, or import your collection to get started.': 'Busca en el catálogo, escanea una carta o importa tu colección para comenzar.',
    'No physical copies found': 'No se encontraron copias físicas',
    'Adjust the filters, or add cards to your collection first.': 'Ajusta los filtros o añade cartas a tu colección.',
    'Add cards to your collection first.': 'Añade cartas a tu colección primero.',
    'No copies match these filters': 'Ninguna copia coincide con estos filtros',
    'Your deck library is empty': 'Tu biblioteca de mazos está vacía',
    'Build your first deck or import a list you already have.': 'Crea tu primer mazo o importa una lista que ya tengas.',
    'Create your first deck': 'Crear mi primer mazo',
    'No cards to show': 'No hay cartas para mostrar',
    'Add cards to this deck or adjust the filters.': 'Añade cartas a este mazo o ajusta los filtros.',
    'No cards match these filters': 'Ninguna carta coincide con estos filtros',
    'Clear a filter or try a different search.': 'Quita algún filtro o prueba otra búsqueda.',
    'This deck has no cards yet': 'Este mazo aún no tiene cartas',
    'Add cards from your collection or search the catalog.': 'Añade cartas de tu colección o busca en el catálogo.',
    'Physical copies…': 'Copias físicas…',
    'Physical copies': 'Copias físicas',
    '← Collection': '← Colección',
    'Show all copies': 'Mostrar todas las copias',
    '{count} physical copies': '{count} copias físicas',
    'Filter copies…': 'Filtrar copias…',
    'Edit selected copy…': 'Editar copia seleccionada…',
    'Delete selected copy…': 'Eliminar copia seleccionada…',
    'Edit physical copy…': 'Editar copia física…',
    'Delete physical copy…': 'Eliminar copia física…',
    'Physical copy details': 'Detalles de la copia física',
    'Assigned to {deck} ({section}).': 'Asignada a {deck} ({section}).',
    'Delete physical copy': 'Eliminar copia física',
    'Delete this physical copy of {label}?': '¿Eliminar esta copia física de {label}?',
    'Unknown': 'Desconocido',
    'Purchase price': 'Precio de compra',
    'View physical copies…': 'Ver copias físicas…',
    'Multiple': 'Varias',
    'Tools ▾': 'Herramientas ▾',
    'Card location, condition, and notes…': 'Ubicación, estado y notas…',
    'Edit location and condition…': 'Editar ubicación y estado…',
    'Wishlist and missing cards…': 'Lista de deseos y cartas faltantes…',
    'Set completion…': 'Progreso de colección…',
    'Life and table counters…': 'Vida y contadores de mesa…',
    'Deck tools…': 'Herramientas del mazo…',
    'Deck tools': 'Herramientas del mazo',
    'Card location and condition': 'Ubicación y estado de carta',
    'These details apply to every copy of this printing and finish in the inventory.': 'Estos detalles se aplican a todas las copias de esta impresión y acabado del inventario.',
    'Example: Binder 2 · Page 5': 'Ejemplo: carpeta 2 · página 5',
    'Physical location': 'Ubicación física',
    'Date added': 'Fecha de ingreso',
    'YYYY-MM-DD; blank means unknown': 'AAAA-MM-DD; vacío significa desconocida',
    'Enter a valid date in YYYY-MM-DD format.': 'Escribe una fecha válida con formato AAAA-MM-DD.',
    'Condition': 'Estado',
    'Near Mint': 'Casi nueva',
    'Lightly Played': 'Poco jugada',
    'Moderately Played': 'Moderadamente jugada',
    'Heavily Played': 'Muy jugada',
    'Damaged': 'Dañada',
    'Alteration or physical-card details': 'Alteración u otros detalles físicos',
    'Wishlist and missing cards': 'Lista de deseos y cartas faltantes',
    'Search the local catalog…': 'Buscar en el catálogo local…',
    'Add / update': 'Añadir / actualizar',
    'Remove selected': 'Quitar seleccionada',
    'Quantity': 'Cantidad',
    'Optional note': 'Nota opcional',
    'Wanted': 'Objetivo',
    'Owned': 'Tienes',
    'Owned copies': 'Copias en inventario',
    'Still needed': 'Faltan',
    'Est. value (USD)': 'Valor aprox. (USD)',
    'Collection progress': 'Progreso de colección',
    'Set / expansion': 'Edición / expansión',
    'Rarity filter': 'Filtro de rareza',
    'All rarities': 'Todas las rarezas',
    '{owned} of {total} printings owned ({percent:.1f}%).': 'Tienes {owned} de {total} impresiones ({percent:.1f}%).',
    'Table tools': 'Herramientas de mesa',
    'Player {number}': 'Jugador {number}',
    'Poison': 'Veneno',
    'Energy': 'Energía',
    'Experience': 'Experiencia',
    'Commander damage': 'Daño de comandante',
    'Roll a d20': 'Lanzar un d20',
    'Main deck cards: {count}': 'Cartas en el mazo principal: {count}',
    'Cards with cached rules: {count}': 'Cartas con reglas guardadas: {count}',
    'Mana value curve': 'Curva de valor de maná',
    'Card types': 'Tipos de carta',
    'Mana colors in costs': 'Colores de maná en los costes',
    'Mana production (known rules)': 'Producción de maná (reglas disponibles)',
    'Tokens produced': 'Fichas producidas',
    'No token data in cached rules': 'Sin datos de fichas en las reglas guardadas',
    'Goldfish': 'Prueba en solitario',
    'Stats': 'Estadísticas',
    'Start a goldfish hand to test your opening draw.': 'Inicia una mano de prueba para revisar tu salida.',
    'Shuffle and draw 7': 'Barajar y robar 7',
    'Draw one': 'Robar una',
    'Mulligan': 'Mulligan',
    'Add cards to the main deck before simulating.': 'Añade cartas al mazo principal antes de simular.',
    'Cards in hand: {hand} · Library: {library}': 'Cartas en mano: {hand} · Biblioteca: {library}',
    'Compare': 'Comparar',
    'Compare decks': 'Comparar mazos',
    'Choose another saved deck to find shared cards and copy differences.': 'Elige otro mazo guardado para encontrar cartas compartidas y diferencias de cantidad.',
    'Create another deck to compare lists.': 'Crea otro mazo para comparar las listas.',
    'Shared cards': 'Cartas compartidas',
    'Only in {deck}': 'Solo en {deck}',
    'Main deck cards: {count}': 'Cartas en el mazo principal: {count}',
    'Cards with cached rules: {count}': 'Cartas con reglas guardadas: {count}',
    'Creature': 'Criatura',
    'Instant': 'Instantáneo',
    'Sorcery': 'Conjuro',
    'Artifact': 'Artefacto',
    'Enchantment': 'Encantamiento',
    'Planeswalker': 'Planeswalker',
    'Land': 'Tierra',
    'Battle': 'Batalla',
    'common': 'común',
    'uncommon': 'infrecuente',
    'rare': 'rara',
    'mythic': 'mítica',
    'special': 'especial',
    'Location': 'Ubicación',
    'Near Mint': 'Casi nueva',
    'cards': 'cartas',
    'proxy': 'ejemplo',
    'copies': 'copias',
    'Visual match identified.': 'Coincidencia visual identificada.',
    ' · Match ': ' · Coincidencia ',
    'Lighting is too low. Light the card evenly.': 'Falta luz. Ilumina la carta de manera uniforme.',
    'Possible glare. Tilt the card or move the light.': 'Posible reflejo. Inclina la carta o mueve la luz.',
    'Brawl allows only one commander.': 'Brawl admite un solo comandante.',
    'The selected commander does not meet the card type requirements.': 'El comandante elegido no cumple los requisitos de tipo.',
    'Place the full card against a contrasting background.': 'Coloca una carta completa sobre un fondo contrastante.',
    'Synchronizing the local catalog…': 'Sincronizando el catálogo local…',
    'Synchronizing card catalog': 'Sincronizando el catálogo de cartas',
    'Updating the local card database. The interface will be available again when this finishes.': 'Se está actualizando la base de datos local de cartas. La interfaz volverá a estar disponible al terminar.',
    "{name}: its color identity is outside the commander's color identity.": '{name}: identidad de color fuera de la del comandante.',
})


def set_language(language: str):
    global LANGUAGE
    LANGUAGE = "en" if language == "en" else "es"


def get_language():
    return LANGUAGE


def tr(value: str, language: str | None = None) -> str:
    """Translate an English source string into the selected UI language."""
    if not isinstance(value, str):
        return value
    target = language or LANGUAGE
    if target == "en":
        return value
    if value in EN_ES:
        return EN_ES[value]
    translated = value
    for english, spanish in sorted(EN_ES.items(), key=lambda item: len(item[0]), reverse=True):
        if english.isalpha():
            translated = re.sub(rf"(?<!\w){re.escape(english)}(?!\w)", spanish, translated, flags=re.IGNORECASE)
        else:
            translated = translated.replace(english, spanish)
    return translated


def set_widget_text(widget, text: str, language: str | None = None):
    widget.setProperty("_mtg_i18n_text", text)
    widget.setText(tr(text, language))


def _show_message(icon, parent, title, text, buttons=QMessageBox.StandardButton.Ok,
                  default=QMessageBox.StandardButton.NoButton):
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setWindowTitle(tr(title))
    box.setText(tr(str(text)))
    box.setStandardButtons(buttons)
    if default != QMessageBox.StandardButton.NoButton:
        box.setDefaultButton(default)
    translate_tree(box)
    return box.exec()


def show_information(parent, title, text):
    return _show_message(QMessageBox.Icon.Information, parent, title, text)


def show_warning(parent, title, text):
    return _show_message(QMessageBox.Icon.Warning, parent, title, text)


def show_question(parent, title, text, buttons=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                  default=QMessageBox.StandardButton.NoButton):
    return _show_message(QMessageBox.Icon.Question, parent, title, text, buttons, default)


def _source(obj, property_name: str, current: str) -> str:
    key = f"_mtg_i18n_{property_name}"
    language_key = f"_mtg_i18n_language_{property_name}"
    source = obj.property(key)
    previous_language = obj.property(language_key)
    if source is None or (previous_language and current != tr(source, previous_language)):
        source = current
        obj.setProperty(key, source)
    return source or ""


def translate_tree(root: QWidget, language: str | None = None):
    target = language or LANGUAGE
    widgets = [root, *root.findChildren(QWidget)]
    for page in root.findChildren(QWizardPage):
        for getter_name, setter_name, prop in (("title", "setTitle", "page_title"),
                                               ("subTitle", "setSubTitle", "page_subtitle")):
            getter, setter = getattr(page, getter_name), getattr(page, setter_name)
            source = _source(page, prop, getter())
            setter(tr(source, target))
            page.setProperty(f"_mtg_i18n_language_{prop}", target)
    for widget in widgets:
        for getter_name, setter_name, prop in (
            ("windowTitle", "setWindowTitle", "title"), ("text", "setText", "text"),
            ("toolTip", "setToolTip", "tooltip"), ("placeholderText", "setPlaceholderText", "placeholder"),
            ("accessibleName", "setAccessibleName", "accessible_name"),
            ("statusTip", "setStatusTip", "status_tip"),
        ):
            getter, setter = getattr(widget, getter_name, None), getattr(widget, setter_name, None)
            if callable(getter) and callable(setter):
                value = getter()
                source = _source(widget, prop, value)
                if source:
                    setter(tr(source, target))
                    widget.setProperty(f"_mtg_i18n_language_{prop}", target)
        if isinstance(widget, QComboBox):
            items = getattr(widget, "_mtg_i18n_items", None)
            if items is None:
                items = [widget.itemText(i) for i in range(widget.count())]
                widget._mtg_i18n_items = items
            for index, source in enumerate(items):
                widget.setItemText(index, tr(source, target))
        if isinstance(widget, QTabWidget):
            titles = getattr(widget, "_mtg_i18n_tabs", None)
            if titles is None:
                titles = [widget.tabText(i) for i in range(widget.count())]
                widget._mtg_i18n_tabs = titles
            for index, source in enumerate(titles):
                widget.setTabText(index, tr(source, target))
        if isinstance(widget, (QTableWidget, QTreeWidget)):
            item = widget.horizontalHeaderItem(0) if isinstance(widget, QTableWidget) else widget.headerItem()
            if item is not None:
                columns = getattr(widget, "_mtg_i18n_headers", None)
                if columns is None:
                    if isinstance(widget, QTableWidget):
                        columns = [header.text() if (header := widget.horizontalHeaderItem(i)) else ""
                                   for i in range(widget.columnCount())]
                    else:
                        columns = [item.text(i) for i in range(item.columnCount())]
                    widget._mtg_i18n_headers = columns
                for index, source in enumerate(columns):
                    if isinstance(widget, QTableWidget):
                        header = widget.horizontalHeaderItem(index)
                        if header is not None:
                            header.setText(tr(source, target))
                    else:
                        item.setText(index, tr(source, target))
    menus = ([root] if isinstance(root, QMenu) else []) + root.findChildren(QMenu)
    for action in menus:
        for item in action.actions():
            source = _source(item, "action_text", item.text())
            if source:
                item.setText(tr(source, target))
                item.setProperty("_mtg_i18n_language_action_text", target)
            tip = _source(item, "action_tooltip", item.toolTip())
            if tip:
                item.setToolTip(tr(tip, target))
                item.setProperty("_mtg_i18n_language_action_tooltip", target)
