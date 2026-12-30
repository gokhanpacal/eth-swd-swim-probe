"""Everything the window says, per language.

For another language add a table with the same keys to TEXTS and to ERRORS.
ERRORS translates the messages of stm8.py and stm32.py; {0} and {1} stand for the parts that vary.
"""
import re

TEXTS = {
    "en": {
        "language": "English", "thousands": ",", "decimal": ".",
        "title": "ETH Probe",
        "subtitle": "STM8 and STM32 programmer",
        "light": "Light", "dark": "Dark",
        "address": "Probe name or IP address",
        "chip": "Chip", "auto": "Detected automatically (STM32F1)",
        "selected": "STM8 (set to {part})",
        "detect": "Test connection",
        "file": "Firmware file", "choose": "Choose file", "no_file": "No file selected",
        "file_info": "{size} bytes, {lo} to {hi}",
        "flash": "Program", "backup": "Back up chip", "reset": "Reset chip",
        "log": "Activity",
        "ready": "Ready",
        "detecting": "Connecting to the chip", "flashing": "Programming", "reading": "Reading the chip",
        "resetting": "Resetting the chip",
        "detected": "Connected to {name}", "flashed": "Programmed and verified",
        "same": "The chip already holds this program", "saved": "Backup saved", "was_reset": "Chip restarted",
        "failed": "Failed",
        "log_probe": "Probe firmware {v}",
        "log_chip": "{name}, {flash} KB flash, read-out {ro}", "open": "open", "protected": "protected",
        "log_blocks": "{n} of {total} blocks changed, written and verified in {s} s",
        "log_pages": "{n} of {total} pages changed, written and verified in {s} s",
        "log_saved": "{n} bytes saved to {file}",
        "log_reset": "The program in the chip was restarted",
        "need_file": "Choose a firmware file first",
        "need_host": "Enter the probe's name or IP address",
        "not_found": "The probe \"{host}\" was not found. Check the name or use its IP address",
        "no_probe": "The probe at \"{host}\" does not answer. Check its power and the network cable",
        "lost": "The connection to the probe was lost",
        "busy_close": "The chip is being accessed. Closing now can leave it with an incomplete program. Close anyway?",
        "types_fw": "Firmware (HEX, S-record)", "types_all": "All files", "types_hex": "Intel HEX",
    },
    "tr": {
        "language": "Türkçe", "thousands": ".", "decimal": ",",
        "title": "ETH Probe",
        "subtitle": "STM8 ve STM32 programlayıcı",
        "light": "Açık", "dark": "Koyu",
        "address": "Probe adı veya IP adresi",
        "chip": "Çip", "auto": "Otomatik tanınır (STM32F1)",
        "selected": "STM8 ({part} seçili)",
        "detect": "Bağlantıyı test et",
        "file": "Program dosyası", "choose": "Dosya seç", "no_file": "Dosya seçilmedi",
        "file_info": "{size} bayt, {lo} - {hi}",
        "flash": "Yükle", "backup": "Çipi yedekle", "reset": "Çipi resetle",
        "log": "İşlemler",
        "ready": "Hazır",
        "detecting": "Çipe bağlanılıyor", "flashing": "Yükleniyor", "reading": "Çip okunuyor",
        "resetting": "Çip resetleniyor",
        "detected": "Bağlandı: {name}", "flashed": "Yüklendi ve doğrulandı",
        "same": "Çipte zaten bu program var", "saved": "Yedek kaydedildi", "was_reset": "Çip yeniden başlatıldı",
        "failed": "Başarısız",
        "log_probe": "Probe yazılımı {v}",
        "log_chip": "{name}, {flash} KB flash, okuma koruması {ro}", "open": "kapalı", "protected": "açık",
        "log_blocks": "{total} bloktan {n} tanesi değişti; {s} s içinde yazıldı ve doğrulandı",
        "log_pages": "{total} sayfadan {n} tanesi değişti; {s} s içinde yazıldı ve doğrulandı",
        "log_saved": "{n} bayt kaydedildi: {file}",
        "log_reset": "Çipteki program yeniden başlatıldı",
        "need_file": "Önce bir program dosyası seç",
        "need_host": "Probe adını veya IP adresini yaz",
        "not_found": "\"{host}\" adlı probe bulunamadı. Adı kontrol et veya IP adresini kullan",
        "no_probe": "\"{host}\" adresindeki probe yanıt vermiyor. Beslemesini ve ağ kablosunu kontrol et",
        "lost": "Probe ile bağlantı koptu",
        "busy_close": "Çiple işlem sürüyor. Şimdi kapatırsan çipte yarım kalmış bir program kalabilir. "
                      "Yine de kapatılsın mı?",
        "types_fw": "Program dosyası (HEX, S-record)", "types_all": "Tüm dosyalar", "types_hex": "Intel HEX",
    },
    "de": {
        "language": "Deutsch", "thousands": ".", "decimal": ",",
        "title": "ETH Probe",
        "subtitle": "Programmiergerät für STM8 und STM32",
        "light": "Hell", "dark": "Dunkel",
        "address": "Name oder IP-Adresse der Probe",
        "chip": "Chip", "auto": "Automatisch erkannt (STM32F1)",
        "selected": "STM8 (eingestellt: {part})",
        "detect": "Verbindung testen",
        "file": "Firmware-Datei", "choose": "Datei wählen", "no_file": "Keine Datei gewählt",
        "file_info": "{size} Bytes, {lo} bis {hi}",
        "flash": "Programmieren", "backup": "Chip sichern", "reset": "Chip-Reset",
        "log": "Verlauf",
        "ready": "Bereit",
        "detecting": "Verbindung zum Chip wird aufgebaut", "flashing": "Chip wird programmiert",
        "reading": "Chip wird gelesen", "resetting": "Chip wird zurückgesetzt",
        "detected": "Verbunden mit {name}", "flashed": "Programmiert und geprüft",
        "same": "Der Chip enthält dieses Programm bereits", "saved": "Sicherung gespeichert",
        "was_reset": "Chip neu gestartet",
        "failed": "Fehlgeschlagen",
        "log_probe": "Firmware der Probe: {v}",
        "log_chip": "{name}, {flash} KB Flash, Leseschutz {ro}", "open": "aus", "protected": "aktiv",
        "log_blocks": "{n} von {total} Blöcken geändert, in {s} s geschrieben und geprüft",
        "log_pages": "{n} von {total} Seiten geändert, in {s} s geschrieben und geprüft",
        "log_saved": "{n} Bytes gespeichert: {file}",
        "log_reset": "Das Programm im Chip wurde neu gestartet",
        "need_file": "Zuerst eine Firmware-Datei wählen",
        "need_host": "Name oder IP-Adresse der Probe eingeben",
        "not_found": "Die Probe \"{host}\" wurde nicht gefunden. Namen prüfen oder die IP-Adresse verwenden",
        "no_probe": "Die Probe unter \"{host}\" antwortet nicht. Stromversorgung und Netzwerkkabel prüfen",
        "lost": "Die Verbindung zur Probe wurde unterbrochen",
        "busy_close": "Der Zugriff auf den Chip läuft noch. Beim Schließen kann ein unvollständiges Programm im Chip "
                      "bleiben. Trotzdem schließen?",
        "types_fw": "Firmware (HEX, S-Record)", "types_all": "Alle Dateien", "types_hex": "Intel HEX",
    },
    "fr": {
        "language": "Français", "thousands": "\u202f", "decimal": ",",
        "title": "ETH Probe",
        "subtitle": "Programmateur STM8 et STM32",
        "light": "Clair", "dark": "Sombre",
        "address": "Nom ou adresse IP de la sonde",
        "chip": "Puce", "auto": "Détection automatique (STM32F1)",
        "selected": "STM8 (réglé sur {part})",
        "detect": "Tester la connexion",
        "file": "Fichier du programme", "choose": "Choisir un fichier", "no_file": "Aucun fichier choisi",
        "file_info": "{size} octets, de {lo} à {hi}",
        "flash": "Programmer", "backup": "Sauvegarder", "reset": "Réinitialiser",
        "log": "Journal",
        "ready": "Prêt",
        "detecting": "Connexion à la puce", "flashing": "Programmation en cours", "reading": "Lecture de la puce",
        "resetting": "Réinitialisation de la puce",
        "detected": "Connecté à {name}", "flashed": "Programmé et vérifié",
        "same": "La puce contient déjà ce programme", "saved": "Sauvegarde enregistrée",
        "was_reset": "Puce redémarrée",
        "failed": "Échec",
        "log_probe": "Micrologiciel de la sonde : {v}",
        "log_chip": "{name}, flash de {flash} Ko, protection en lecture {ro}",
        "open": "inactive", "protected": "active",
        "log_blocks": "{n} blocs modifiés sur {total}, écrits et vérifiés en {s} s",
        "log_pages": "{n} pages modifiées sur {total}, écrites et vérifiées en {s} s",
        "log_saved": "{n} octets enregistrés : {file}",
        "log_reset": "Le programme de la puce a été redémarré",
        "need_file": "Choisissez d'abord un fichier",
        "need_host": "Saisissez le nom ou l'adresse IP de la sonde",
        "not_found": "La sonde \"{host}\" est introuvable. Vérifiez le nom ou utilisez son adresse IP",
        "no_probe": "La sonde \"{host}\" ne répond pas. Vérifiez son alimentation et le câble réseau",
        "lost": "La connexion à la sonde a été perdue",
        "busy_close": "Une opération est en cours sur la puce. Fermer maintenant peut y laisser un programme "
                      "incomplet. Fermer quand même ?",
        "types_fw": "Programme (HEX, S-record)", "types_all": "Tous les fichiers", "types_hex": "Intel HEX",
    },
    "es": {
        "language": "Español", "thousands": ".", "decimal": ",",
        "title": "ETH Probe",
        "subtitle": "Programador de STM8 y STM32",
        "light": "Claro", "dark": "Oscuro",
        "address": "Nombre o dirección IP de la sonda",
        "chip": "Chip", "auto": "Detección automática (STM32F1)",
        "selected": "STM8 (configurado: {part})",
        "detect": "Probar la conexión",
        "file": "Archivo del programa", "choose": "Elegir archivo", "no_file": "Ningún archivo elegido",
        "file_info": "{size} bytes, de {lo} a {hi}",
        "flash": "Programar", "backup": "Copiar el chip", "reset": "Reiniciar chip",
        "log": "Actividad",
        "ready": "Listo",
        "detecting": "Conectando con el chip", "flashing": "Programando", "reading": "Leyendo el chip",
        "resetting": "Reiniciando el chip",
        "detected": "Conectado a {name}", "flashed": "Programado y verificado",
        "same": "El chip ya contiene este programa", "saved": "Copia de seguridad guardada",
        "was_reset": "Chip reiniciado",
        "failed": "Error",
        "log_probe": "Firmware de la sonda: {v}",
        "log_chip": "{name}, {flash} KB de flash, protección de lectura {ro}",
        "open": "inactiva", "protected": "activa",
        "log_blocks": "{n} de {total} bloques modificados, escritos y verificados en {s} s",
        "log_pages": "{n} de {total} páginas modificadas, escritas y verificadas en {s} s",
        "log_saved": "{n} bytes guardados: {file}",
        "log_reset": "Se ha reiniciado el programa del chip",
        "need_file": "Elija primero un archivo",
        "need_host": "Escriba el nombre o la dirección IP de la sonda",
        "not_found": "No se encuentra la sonda \"{host}\". Compruebe el nombre o use su dirección IP",
        "no_probe": "La sonda \"{host}\" no responde. Compruebe su alimentación y el cable de red",
        "lost": "Se ha perdido la conexión con la sonda",
        "busy_close": "Hay una operación en curso con el chip. Si cierra ahora, puede quedar un programa incompleto. "
                      "¿Cerrar de todos modos?",
        "types_fw": "Programa (HEX, S-record)", "types_all": "Todos los archivos", "types_hex": "Intel HEX",
    },
}

# English message: (Turkish, German, French, Spanish)
_ERRORS = {
    "no response from the STM8 (check SWIM, NRST, GND and the target's power)": (
        "STM8 yanıt vermiyor (SWIM, NRST, GND ve çipin beslemesini kontrol et)",
        "keine Antwort vom STM8 (SWIM, NRST, GND und die Versorgung des Chips prüfen)",
        "le STM8 ne répond pas (vérifiez SWIM, NRST, GND et l'alimentation de la puce)",
        "el STM8 no responde (compruebe SWIM, NRST, GND y la alimentación del chip)"),
    "the STM8 stayed busy": (
        "STM8 meşgul kaldı", "der STM8 blieb beschäftigt", "le STM8 est resté occupé", "el STM8 siguió ocupado"),
    "corrupted data on SWIM (check the wire length and the pull-up)": (
        "SWIM hattında bozuk veri (kablo uzunluğunu ve pull-up direncini kontrol et)",
        "fehlerhafte Daten auf SWIM (Kabellänge und Pull-up-Widerstand prüfen)",
        "données corrompues sur SWIM (vérifiez la longueur des fils et la résistance de rappel)",
        "datos corruptos en SWIM (compruebe la longitud de los cables y la resistencia pull-up)"),
    "SWIM is not connected": (
        "SWIM bağlantısı kurulmadı", "SWIM ist nicht verbunden", "SWIM n'est pas connecté",
        "SWIM no está conectado"),
    "the SWIM line is always low (pull-up missing or a short)": (
        "SWIM hattı sürekli düşük (pull-up direnci yok veya kısa devre var)",
        "die SWIM-Leitung ist immer low (Pull-up-Widerstand fehlt oder Kurzschluss)",
        "la ligne SWIM reste à l'état bas (résistance de rappel absente ou court-circuit)",
        "la línea SWIM está siempre a nivel bajo (falta la resistencia pull-up o hay un cortocircuito)"),
    "SWIM rises too slowly: fit 680 ohm to 1 kohm between SWIM and the STM8's supply": (
        "SWIM hattı çok yavaş yükseliyor: SWIM ile STM8'in beslemesi arasına 680 ohm - 1 kohm direnç tak",
        "SWIM steigt zu langsam an: 680 Ohm bis 1 kOhm zwischen SWIM und die Versorgung des STM8 schalten",
        "SWIM monte trop lentement : placez 680 ohms à 1 kohm entre SWIM et l'alimentation du STM8",
        "SWIM sube demasiado despacio: ponga de 680 ohmios a 1 kohmio entre SWIM y la alimentación del STM8"),
    "SWIM error {0}": ("SWIM hatası {0}", "SWIM-Fehler {0}", "erreur SWIM {0}", "error de SWIM {0}"),
    "the probe closed the connection (is another program using it?)": (
        "probe bağlantıyı kapattı (başka bir program kullanıyor olabilir mi?)",
        "die Probe hat die Verbindung geschlossen (verwendet sie ein anderes Programm?)",
        "la sonde a fermé la connexion (un autre programme l'utilise-t-il ?)",
        "la sonda cerró la conexión (¿la está usando otro programa?)"),
    "bad answer from the probe": (
        "probe'dan geçersiz yanıt geldi", "ungültige Antwort der Probe", "réponse invalide de la sonde",
        "respuesta no válida de la sonda"),
    "the probe does not know this command, update its firmware": (
        "probe bu komutu tanımıyor, yazılımını güncelle",
        "die Probe kennt diesen Befehl nicht, ihre Firmware aktualisieren",
        "la sonde ne connaît pas cette commande, mettez à jour son micrologiciel",
        "la sonda no conoce este comando, actualice su firmware"),
    "could not unlock the {0}": (
        "{0} kilidi açılamadı", "{0} konnte nicht entsperrt werden", "impossible de déverrouiller : {0}",
        "no se pudo desbloquear: {0}"),
    "block 0x{0} is write protected": (
        "0x{0} bloğu yazmaya karşı korumalı", "Block 0x{0} ist schreibgeschützt",
        "le bloc 0x{0} est protégé en écriture", "el bloque 0x{0} está protegido contra escritura"),
    "programming block 0x{0} did not finish": (
        "0x{0} bloğunun yazılması tamamlanmadı", "das Programmieren von Block 0x{0} wurde nicht fertig",
        "la programmation du bloc 0x{0} ne s'est pas terminée", "la programación del bloque 0x{0} no terminó"),
    "address 0x{0} is outside the flash and EEPROM of {1}": (
        "0x{0} adresi {1} çipinin flash ve EEPROM alanının dışında",
        "Adresse 0x{0} liegt außerhalb von Flash und EEPROM des {1}",
        "l'adresse 0x{0} est hors de la flash et de l'EEPROM du {1}",
        "la dirección 0x{0} está fuera de la flash y la EEPROM del {1}"),
    "address 0x{0} is outside the {1} KB flash": (
        "0x{0} adresi {1} KB'lık flash alanının dışında", "Adresse 0x{0} liegt außerhalb des Flash ({1} KB)",
        "l'adresse 0x{0} est hors de la flash de {1} Ko", "la dirección 0x{0} está fuera de la flash de {1} KB"),
    "the chip is read-out protected": (
        "çip okumaya karşı korumalı", "der Chip hat einen aktiven Leseschutz",
        "la puce est protégée en lecture", "el chip está protegido contra lectura"),
    "the chip is read-out protected; removing that erases it, so this tool does not do it": (
        "çip okumaya karşı korumalı; korumayı kaldırmak çipi sildiği için bu araç bunu yapmaz",
        "der Chip hat einen aktiven Leseschutz; ihn aufzuheben löscht den Chip, daher macht dieses Programm das nicht",
        "la puce est protégée en lecture ; lever la protection efface la puce, cet outil ne le fait donc pas",
        "el chip está protegido contra lectura; quitar la protección borra el chip, por eso esta herramienta no lo hace"),
    "verify failed at 0x{0}: wrote {1}, read {2}": (
        "0x{0} adresinde doğrulama başarısız: yazılan {1}, okunan {2}",
        "Prüfung bei 0x{0} fehlgeschlagen: {1} geschrieben, {2} gelesen",
        "échec de la vérification à 0x{0} : écrit {1}, lu {2}",
        "la verificación falló en 0x{0}: escrito {1}, leído {2}"),
    "{0}: line {1} is not a valid HEX or S-record line": (
        "{0}: {1}. satır geçerli bir HEX veya S-record satırı değil",
        "{0}: Zeile {1} ist keine gültige HEX- oder S-Record-Zeile",
        "{0} : la ligne {1} n'est pas une ligne HEX ou S-record valide",
        "{0}: la línea {1} no es una línea HEX o S-record válida"),
    "{0}: no data": ("{0}: dosyada veri yok", "{0}: keine Daten", "{0} : aucune donnée", "{0}: no hay datos"),
    "{0}: no end record, the file looks cut off": (
        "{0}: bitiş kaydı yok, dosya yarım kalmış görünüyor",
        "{0}: kein Endeintrag, die Datei scheint abgeschnitten zu sein",
        "{0} : pas d'enregistrement de fin, le fichier semble tronqué",
        "{0}: falta el registro final, el archivo parece incompleto"),
    "no response from the STM32 (check SWCLK, SWDIO, GND and the target's power)": (
        "STM32 yanıt vermiyor (SWCLK, SWDIO, GND ve çipin beslemesini kontrol et)",
        "keine Antwort vom STM32 (SWCLK, SWDIO, GND und die Versorgung des Chips prüfen)",
        "le STM32 ne répond pas (vérifiez SWCLK, SWDIO, GND et l'alimentation de la puce)",
        "el STM32 no responde (compruebe SWCLK, SWDIO, GND y la alimentación del chip)"),
    "SWD access failed (ack {0})": (
        "SWD erişimi başarısız (ack {0})", "SWD-Zugriff fehlgeschlagen (ack {0})", "échec de l'accès SWD (ack {0})",
        "falló el acceso SWD (ack {0})"),
    "SWD access failed near 0x{0} (ack {1})": (
        "0x{0} adresi civarında SWD erişimi başarısız (ack {1})",
        "SWD-Zugriff nahe 0x{0} fehlgeschlagen (ack {1})",
        "échec de l'accès SWD près de 0x{0} (ack {1})", "falló el acceso SWD cerca de 0x{0} (ack {1})"),
    "the probe does not offer SWD": (
        "probe SWD desteklemiyor", "die Probe bietet kein SWD", "la sonde ne propose pas SWD",
        "la sonda no ofrece SWD"),
    "the STM32's debug port did not power up": (
        "STM32'nin hata ayıklama birimi açılmadı", "der Debug-Port des STM32 ließ sich nicht einschalten",
        "le port de débogage du STM32 ne s'est pas activé", "el puerto de depuración del STM32 no se activó"),
    "unsupported chip (device id 0x{0}), this tool knows STM32F1 only": (
        "desteklenmeyen çip (kimlik 0x{0}), bu araç yalnızca STM32F1 tanıyor",
        "nicht unterstützter Chip (Geräte-ID 0x{0}), dieses Programm kennt nur STM32F1",
        "puce non prise en charge (identifiant 0x{0}), cet outil ne connaît que les STM32F1",
        "chip no compatible (identificador 0x{0}), esta herramienta solo conoce STM32F1"),
    "the STM32 did not stop after a reset": (
        "STM32 resetten sonra durmadı", "der STM32 hat nach dem Reset nicht angehalten",
        "le STM32 ne s'est pas arrêté après la réinitialisation", "el STM32 no se detuvo tras el reinicio"),
    "the flash stays busy at 0x{0}": (
        "flash 0x{0} adresinde meşgul kaldı", "der Flash bleibt bei 0x{0} beschäftigt",
        "la flash reste occupée à 0x{0}", "la flash sigue ocupada en 0x{0}"),
    "page 0x{0} is write protected": (
        "0x{0} sayfası yazmaya karşı korumalı", "Seite 0x{0} ist schreibgeschützt",
        "la page 0x{0} est protégée en écriture", "la página 0x{0} está protegida contra escritura"),
    "programming failed at 0x{0}": (
        "0x{0} adresinde yazma başarısız", "Programmieren bei 0x{0} fehlgeschlagen",
        "échec de la programmation à 0x{0}", "falló la programación en 0x{0}"),
}
ERRORS = {lang: {en: t[i] for en, t in _ERRORS.items()} for i, lang in enumerate(("tr", "de", "fr", "es"))}
_PATTERNS = {en: re.compile("(.+)".join(re.escape(p) for p in re.split(r"\{\d\}", en)), re.S) for en in _ERRORS}


def translate_error(lang, text):
    """Unknown messages, for example from Windows, stay as they are."""
    for en, translated in ERRORS.get(lang, {}).items():
        m = _PATTERNS[en].fullmatch(text)
        if m:
            return translated.format(*m.groups())
    return text
