"""
Internationalization: message translations and language helpers.
"""

SUPPORTED_LANGUAGES = {"en", "it"}
DEFAULT_LANGUAGE = "en"

MESSAGES = {
    "en": {
        # Command menu (published at startup)
        "command_start": "Register your account",
        "command_add_channel": "Add a channel to monitor",
        "command_list_channels": "Show the monitored channels",
        "command_requests": "Pending channel requests (owner)",
        "command_remove_channel": "Remove a channel from monitoring",
        "command_watch": "Add a product to monitor",
        "command_list_products": "Show your monitored products",
        "command_track": "Track a product page in a shop",
        "track_ask_link": "Send the link of the product page. Supported shops: {shops}. (type /cancel to abort)",
        "track_not_supported": "That is not a product link from a supported shop. Supported shops: {shops}.",
        "track_checking": "Reading the price...",
        "track_page_error": "I couldn't read the price from that page ({error}). Try again later with /track.",
        "track_pick_product": "Is this a new product, or the same product as one you already follow?\n{items}",
        "track_new_product": "New product: {name}",
        "track_ask_price": "Current price: {price:.2f}.\nAt what price do you want to be notified? Enter a price, or /skip to be notified of every price drop.",
        "track_already": "You already track '{product}' at {shop}.",
        "track_active": "Tracking '{product}' at {shop}: now {price:.2f}, notify {target}. Prices are checked every few hours.",
        "shop_link_error": " (last check failed)",
        "shop_price_drop": "📉 Price drop: '{product}' at {shop} is now {price:.2f} (was {old_price:.2f}, -{percent}%)\n{url}",
        "shop_back_in_stock": "✅ Back in stock: '{product}' at {shop}, {price:.2f}\n{url}",
        "shop_recent_low": "🔥 Lowest price in {days} days (or since tracking began)",
        "shop_price_target": "Target price reached: '{product}' at {shop} is {price:.2f}\n{url}",
        "command_unwatch": "Remove a product from monitoring",
        "command_history": "View price history for a product",
        "command_pause": "Pause notifications",
        "command_resume": "Resume notifications",
        "command_stats": "View your statistics",
        "command_list_categories": "Show products grouped by category",

        # Auth / generic
        "not_authorized": "You are not authorized to use this bot.",
        "users_only": "This bot works only for user accounts, in a private chat.",
        "operation_cancelled": "Operation cancelled.",
        "timed_out": "Timed out. Try again with {command}.",
        "invalid_choice": "Invalid choice. Try again with {command}.",
        "number_out_of_range": "Number out of range. Try again with {command}.",

        # /start
        "welcome": "Hi {name}, welcome! Use /watch to follow a product, also in one message: /watch <name or Amazon link>. /list_channels shows the channels monitored for everyone.",
        "welcome_shops": "Hi {name}, welcome! Send /track with a product link from a shop to follow its price. /list_products shows your products and their prices in each shop.",
        "folder_channels_monitored": "Channels monitored from your Telegram folder «{folder}»: {count}. Channels you add to it or remove from it follow within 10 minutes.",

        # /add_channel
        "add_channel_prompt": "Send the channel username or an invite link (t.me/+...). Type /cancel to abort.",
        "invalid_invite_link": "Invalid invite link.",
        "invalid_channel_id": "Invalid channel identifier. Use only letters, numbers and underscores (e.g. deals_tech).",
        "scanning_messages": "Scanning existing messages...",
        "backfill_matches": "Backfill complete: {count} matches found!",
        "backfill_no_matches": "Backfill complete: no matches found.",

        # /list_channels
        "no_channels": "No channels are monitored.",
        "monitored_channels": "Monitored channels:\n{channels}",
        "your_pending_requests": "\n\nYour requests waiting for the owner (+ add, − remove):\n{requests}",
        "no_requests": "No channel requests are pending.",

        # /watch
        "watch_ask_product": "What product do you want to monitor? Type its name or send an Amazon product link. (type /cancel to abort)",
        "watch_asin_keywords": "Amazon product {asin}: posts linking to it will match.\nSuggested keywords, to also match other variants and posts without the link: {keywords}\nReply 'ok' to accept, type your own keywords, or /skip to match by link only.",
        "watch_link_not_product": "I can't read an Amazon product from that link. Try again with /watch, sending the product name or a link like amazon.it/dp/… or amzn.eu/d/….",
        "watch_asin_no_keywords": "Amazon product {asin}: posts linking to it will match.\nType keywords to also match other variants and posts without the link, or /skip to match by link only.",
        "watch_ask_price": "At what price do you want to be notified?\nEnter a price (e.g. 799) or /skip to be notified at any price.",
        "watch_name_no_keywords": "The product name needs letters or digits. Try again with /watch.",
        "watch_invalid_price": "Invalid price. Try again with /watch.",
        "watch_ask_category": "Category? (e.g. electronics, clothing, home)\nType /skip to skip.",
        "watch_already_monitoring": "You are already monitoring '{product}'.",
        "watch_suggest_price": "From history, the lowest price found for '{product}' is {price:.2f}.\nDo you want to use {price:.2f} as target price?\nReply 'yes' to accept, or enter a different price.",
        "watch_active": "Monitoring active: '{product}'{price_info}{cat_info}",
        "watch_price_info": " at {price}",
        "any_price": "any price",
        "no_price": "N/A",

        # /list_products
        "no_products": "You are not monitoring any products. Use /watch to start.",
        "no_products_short": "You are not monitoring any products.",
        "your_products": "Your monitored products:\n{products}",

        # /unwatch
        "unwatch_prompt": "Which product do you want to remove? Enter the number:\n{items}\n\n/cancel to abort",
        "unwatched": "Removed: '{product}'",

        # /history
        "history_prompt": "Which product do you want to see history for?\n{items}\n\n/cancel to abort",
        "history_empty": "No matches found for '{product}'.",
        "history_header": "History for '{product}' (last {count} matches):",

        # /add
        "command_add": "Add a product by name: search the shops and pick it",
        "add_ask_name": "Which product are you looking for? Send its name, for example: airpods pro 3. (/cancel to abort)",
        "button_add_by_name": "🔎 Add by name",
        "search_searching": "Searching '{query}' in {shops}...",
        "search_results": "Results for '{query}'. The ticked ones ✅ are tracked together as one product with one target price: tap a number to tick or untick it, then Track.",
        "search_track_ticked": "📌 Track {count} ticked",
        "search_none_ticked": "Tick at least one result first.",
        "add_ask_price": "Cheapest now: {price:.2f} at {shop}.\nAt what price do you want to be notified, in any of these shops? Enter a price, or /skip to be notified of every price drop.",
        "add_active": "Tracking '{product}' in {count} shop pages: {shops}. Notify {target}. Prices are checked every few hours.",
        "add_failed_pages": "Could not read: {shops}. Not tracked.",
        "search_none": "Nothing found for '{query}'. Try other words, or send /track with the product's link.",
        "search_failed_shops": "Could not search in: {shops}.",
        "search_expired": "These results are out of date: search again with /add.",

        # Product buttons
        "button_my_products": "📦 My products",
        "button_chart": "📈 Chart",
        "button_check": "🔄 Check now",
        "button_target": "🎯 Set target",
        "button_remove": "🗑 Remove",
        "button_remove_yes": "🗑 Yes, remove",
        "button_cancel": "Cancel",
        "button_back": "« My products",
        "button_open": "📦 Product",
        "products_tap": "Tap a product for its chart, a price check, its target or to remove it.",
        "product_gone": "This product is no longer tracked.",
        "card_target": "🎯 Notify at or below €{price:.2f}",
        "card_no_target": "🔔 No target: notified on {mode}",
        "alert_mode_drop": "every price drop",
        "alert_mode_drop5": "drops of 5% or more",
        "alert_mode_drop10": "drops of 10% or more",
        "alert_mode_low": "new 90-day lows only",
        "button_alerts": "🔔 Change alerts",
        "card_out_of_stock": " ❌ out of stock",
        "card_checked": "Checked {ago}",
        "card_no_links": "No shop page tracked: add one with /track.",
        "never": "never",
        "minutes_ago": "{n} min ago",
        "hours_ago": "{n} h ago",
        "days_ago": "{n} days ago",
        "chart_drawing": "Drawing the chart...",
        "checking_now": "Checking the shops...",
        "target_ask": "Send the price to be notified at (for example 199.99), or /skip to be notified of every price drop. /cancel to abort.",
        "remove_confirm": "Stop tracking '{product}' and delete its price history?",

        # /chart
        "command_chart": "Price chart and lowest/highest prices of a product",
        "chart_no_products": "You don't track any shop page yet. Use /track to add one.",
        "chart_prompt": "Which product's chart do you want to see?\n{items}\n\n/cancel to abort",
        "chart_empty": "No prices recorded for '{product}' yet.",
        "chart_title": "{product}\nTracked since {since}. Cheapest price across shops:",
        "chart_now": "Now: €{price:.2f} at {shop}",
        "chart_lowest": "Lowest: €{price:.2f} at {shop} ({date})",
        "chart_highest": "Highest: €{price:.2f} at {shop} ({date})",
        "chart_average": "Average: €{price:.2f}",
        "chart_target": "Your target: €{price:.2f}",
        "chart_lowest_recent": "🔥 Lowest price in {days} days (or since tracking began)",

        # /pause & /resume
        "paused": "Notifications paused. Use /resume to reactivate.",
        "resumed": "Notifications reactivated!",

        # /stats
        "stats_header": "Your stats:",
        "stats_products": "  Monitored products: {count}",
        "stats_channels": "  Monitored channels: {count}",
        "stats_matches": "  Total matches: {count}",
        "stats_top_product": "  Top product: {name} ({count} matches)",
        "stats_top_channel": "  Top channel: {name} ({count} matches)",
        "stats_last_match": "  Last match: {date}",

        # /list_categories
        "categories_header": "Products by category:",
        "uncategorized": "Uncategorized",

        # Notifications (channel_listener / backfill)
        "notify_match": "'{product}' found in {channel}!\n{price_line}{text}{offer_line}{link_line}",
        "notify_price_line": "Price found: {price:.2f} (target: {target:.2f})\n\n",
        "notify_offer_line": "\n\nOffer: {url}",
        "notify_link_line": "\n\nGo to message: {link}",
        "notify_backfill_match": "[Backfill] '{product}' found in {channel}!\n{price_line}{text}{offer_line}{link_line}",
        "notify_backfill_price_line": "{price:.2f} (target: {target:.2f})\n\n",

        # join/leave channel
        "channel_added": "Channel monitored: {channel}",
        "channel_already_monitored": "Already monitored: {channel}",
        "request_sent": "Request sent to the bot owner: {channel}. You will get their answer here.",
        "request_already_pending": "You already asked for {channel}: the request waits for the owner.",
        "request_other_pending": "A request about {channel} already waits for the owner.",
        "request_owner_add": "{requester} asks to monitor {channel}.",
        "request_owner_remove": "{requester} asks to stop monitoring {channel}. Approving makes your account leave the channel.",
        "owner_only_button": "Only the bot owner decides channel requests.",
        "request_already_decided": "This request was already decided.",
        "request_still_pending": "The request is still pending.",
        "request_approved_add": "Your request was approved: {channel} is now monitored.",
        "request_approved_remove": "Your request was approved: {channel} is no longer monitored.",
        "reject_reason_prompt": "Why do you reject the request for {channel}? The requesters will read it. /cancel to decide later.",
        "reject_reason_required": "A reason is required.",
        "request_rejected": "Request rejected: {channel}",
        "request_rejected_requester": "Your request for {channel} was rejected: {reason}",
        "requester_username": "@{name}",
        "requester_id": "user {id}",
        "requesters_separator": ", ",
        "invite_label": "t.me/+{hash}…",
        "pending_line_add": "+ {channel}",
        "pending_line_remove": "− {channel}",
        "approve": "Approve",
        "reject": "Reject",
        "channels_owner_only": "Only the bot owner chooses the monitored channels.",
        "folder_add_failed": "Your account joined {channel} but could not add it to the folder «{folder}» (full, or missing?): the channel is not monitored.",
        "join_channel_failed": "Failed to join channel. Please check the link.",

        # /remove_channel
        "remove_channel_prompt": "Which channel do you want to remove? Enter the number:\n{items}\n\n/cancel to abort",
        "channel_removed": "Channel no longer monitored, your account left it: {channel}",
        "channel_removed_not_left": "Channel no longer monitored, but your account could not leave it: {channel}",
        "folder_remove_failed": "Could not take {channel} out of the folder «{folder}» (missing?): it is still monitored.",

        # Daily summary
        "summary_header": "Daily summary ({count} matches):",
        "summary_product": "\n {name} ({count} matches):",
        "summary_more": "  ... and {count} more",
    },

    "it": {
        # Command menu (published at startup)
        "command_start": "Registra il tuo account",
        "command_add_channel": "Aggiungi un canale da monitorare",
        "command_list_channels": "Mostra i canali monitorati",
        "command_requests": "Richieste sui canali in attesa (proprietario)",
        "command_remove_channel": "Togli un canale dal monitoraggio",
        "command_watch": "Aggiungi un prodotto da monitorare",
        "command_list_products": "Mostra i tuoi prodotti monitorati",
        "command_track": "Segui la pagina di un prodotto in un negozio",
        "track_ask_link": "Invia il link della pagina del prodotto. Negozi supportati: {shops}. (scrivi /annulla per annullare)",
        "track_not_supported": "Non è il link di un prodotto di un negozio supportato. Negozi supportati: {shops}.",
        "track_checking": "Leggo il prezzo...",
        "track_page_error": "Non riesco a leggere il prezzo da quella pagina ({error}). Riprova più tardi con /track.",
        "track_pick_product": "È un nuovo prodotto, o lo stesso di uno che segui già?\n{items}",
        "track_new_product": "Nuovo prodotto: {name}",
        "track_ask_price": "Prezzo attuale: {price:.2f}.\nA quale prezzo vuoi essere notificato? Inserisci un prezzo, o /salta per essere notificato a ogni ribasso.",
        "track_already": "Segui già '{product}' su {shop}.",
        "track_active": "Seguo '{product}' su {shop}: ora {price:.2f}, notifica {target}. I prezzi vengono controllati ogni qualche ora.",
        "shop_link_error": " (ultimo controllo fallito)",
        "shop_price_drop": "📉 Ribasso: '{product}' su {shop} ora costa {price:.2f} (prima {old_price:.2f}, -{percent}%)\n{url}",
        "shop_back_in_stock": "✅ Di nuovo disponibile: '{product}' su {shop}, {price:.2f}\n{url}",
        "shop_recent_low": "🔥 Prezzo più basso degli ultimi {days} giorni (o da quando è seguito)",
        "shop_price_target": "Prezzo obiettivo raggiunto: '{product}' su {shop} costa {price:.2f}\n{url}",
        "command_unwatch": "Togli un prodotto dal monitoraggio",
        "command_history": "Storico prezzi di un prodotto",
        "command_pause": "Metti in pausa le notifiche",
        "command_resume": "Riattiva le notifiche",
        "command_stats": "Le tue statistiche",
        "command_list_categories": "Prodotti per categoria",

        # Auth / generic
        "not_authorized": "Non sei autorizzato ad usare questo bot.",
        "users_only": "Questo bot funziona solo con account utente, in una chat privata.",
        "operation_cancelled": "Operazione annullata.",
        "timed_out": "Tempo scaduto. Riprova con {command}.",
        "invalid_choice": "Scelta non valida. Riprova con {command}.",
        "number_out_of_range": "Numero fuori intervallo. Riprova con {command}.",

        # /start
        "welcome": "Ciao {name}, benvenuto! Usa /watch per seguire un prodotto, anche in un solo messaggio: /watch <nome o link Amazon>. /list_channels mostra i canali monitorati per tutti.",
        "welcome_shops": "Ciao {name}, benvenuto! Invia /track con il link di un prodotto di un negozio per seguirne il prezzo. /list_products mostra i tuoi prodotti e i loro prezzi in ogni negozio.",
        "folder_channels_monitored": "Canali monitorati dal tuo folder Telegram «{folder}»: {count}. I canali che aggiungi o togli dal folder vengono aggiornati entro 10 minuti.",

        # /add_channel
        "add_channel_prompt": "Invia il nome utente del canale o un link di invito (t.me/+...). Scrivi /annulla per annullare.",
        "invalid_invite_link": "Link di invito non valido.",
        "invalid_channel_id": "Identificativo canale non valido. Usa solo lettere, numeri e underscore (es. offerte_tech).",
        "scanning_messages": "Scansione messaggi esistenti...",
        "backfill_matches": "Scansione completata: {count} corrispondenze trovate!",
        "backfill_no_matches": "Scansione completata: nessuna corrispondenza trovata.",

        # /list_channels
        "no_channels": "Nessun canale è monitorato.",
        "monitored_channels": "Canali monitorati:\n{channels}",
        "your_pending_requests": "\n\nLe tue richieste in attesa del proprietario (+ aggiungi, − togli):\n{requests}",
        "no_requests": "Nessuna richiesta sui canali in attesa.",

        # /watch
        "watch_ask_product": "Quale prodotto vuoi monitorare? Scrivi il nome o invia il link di un prodotto Amazon. (scrivi /annulla per annullare)",
        "watch_asin_keywords": "Prodotto Amazon {asin}: i post con un link a questo prodotto verranno segnalati.\nParole chiave suggerite, per segnalare anche altre varianti e post senza link: {keywords}\nRispondi 'ok' per accettare, scrivi le tue parole chiave, o /salta per usare solo il link.",
        "watch_link_not_product": "Non riesco a leggere un prodotto Amazon da quel link. Riprova con /watch, inviando il nome del prodotto o un link come amazon.it/dp/… o amzn.eu/d/….",
        "watch_asin_no_keywords": "Prodotto Amazon {asin}: i post con un link a questo prodotto verranno segnalati.\nScrivi delle parole chiave per segnalare anche altre varianti e post senza link, o /salta per usare solo il link.",
        "watch_ask_price": "A quale prezzo vuoi essere notificato?\nInserisci un prezzo (es. 799) o /salta per essere notificato a qualsiasi prezzo.",
        "watch_name_no_keywords": "Il nome del prodotto deve contenere lettere o numeri. Riprova con /watch.",
        "watch_invalid_price": "Prezzo non valido. Riprova con /watch.",
        "watch_ask_category": "Categoria? (es. elettronica, abbigliamento, casa)\nScrivi /salta per saltare.",
        "watch_already_monitoring": "Stai gi\u00e0 monitorando '{product}'.",
        "watch_suggest_price": "Dallo storico, il prezzo pi\u00f9 basso trovato per '{product}' \u00e8 {price:.2f}.\nVuoi usare {price:.2f} come prezzo obiettivo?\nRispondi 's\u00ec' per accettare, o inserisci un prezzo diverso.",
        "watch_active": "Monitoraggio attivo: '{product}'{price_info}{cat_info}",
        "watch_price_info": " a {price}",
        "any_price": "qualsiasi prezzo",
        "no_price": "N/D",

        # /list_products
        "no_products": "Non stai monitorando nessun prodotto. Usa /watch per iniziare.",
        "no_products_short": "Non stai monitorando nessun prodotto.",
        "your_products": "I tuoi prodotti monitorati:\n{products}",

        # /unwatch
        "unwatch_prompt": "Quale prodotto vuoi rimuovere? Inserisci il numero:\n{items}\n\n/annulla per annullare",
        "unwatched": "Rimosso: '{product}'",

        # /history
        "history_prompt": "Di quale prodotto vuoi vedere lo storico?\n{items}\n\n/annulla per annullare",
        "history_empty": "Nessuna corrispondenza trovata per '{product}'.",
        "history_header": "Storico per '{product}' (ultime {count} corrispondenze):",

        # /add
        "command_add": "Aggiungi un prodotto per nome: cerca nei negozi e sceglilo",
        "add_ask_name": "Quale prodotto cerchi? Invia il nome, per esempio: airpods pro 3. (/annulla per annullare)",
        "button_add_by_name": "🔎 Aggiungi per nome",
        "search_searching": "Cerco '{query}' su {shops}...",
        "search_results": "Risultati per '{query}'. Quelli spuntati ✅ sono seguiti insieme come un solo prodotto con un solo prezzo obiettivo: tocca un numero per spuntarlo o no, poi Segui.",
        "search_track_ticked": "📌 Segui {count} spuntati",
        "search_none_ticked": "Spunta prima almeno un risultato.",
        "add_ask_price": "Il più economico ora: {price:.2f} su {shop}.\nA quale prezzo vuoi essere notificato, in uno qualsiasi di questi negozi? Inserisci un prezzo, o /salta per essere notificato a ogni ribasso.",
        "add_active": "Seguo '{product}' in {count} pagine di negozi: {shops}. Notifica {target}. I prezzi vengono controllati ogni qualche ora.",
        "add_failed_pages": "Non riesco a leggere: {shops}. Non seguiti.",
        "search_none": "Nessun risultato per '{query}'. Prova altre parole, o invia /track con il link del prodotto.",
        "search_failed_shops": "Ricerca non riuscita su: {shops}.",
        "search_expired": "Questi risultati non sono più validi: cerca di nuovo con /add.",

        # Product buttons
        "button_my_products": "📦 I miei prodotti",
        "button_chart": "📈 Grafico",
        "button_check": "🔄 Controlla ora",
        "button_target": "🎯 Prezzo obiettivo",
        "button_remove": "🗑 Rimuovi",
        "button_remove_yes": "🗑 Sì, rimuovi",
        "button_cancel": "Annulla",
        "button_back": "« I miei prodotti",
        "button_open": "📦 Prodotto",
        "products_tap": "Tocca un prodotto per il grafico, un controllo del prezzo, l'obiettivo o per rimuoverlo.",
        "product_gone": "Questo prodotto non è più seguito.",
        "card_target": "🎯 Notifica a €{price:.2f} o meno",
        "card_no_target": "🔔 Nessun obiettivo: notifica per {mode}",
        "alert_mode_drop": "ogni ribasso",
        "alert_mode_drop5": "ribassi del 5% o più",
        "alert_mode_drop10": "ribassi del 10% o più",
        "alert_mode_low": "solo nuovi minimi a 90 giorni",
        "button_alerts": "🔔 Cambia avvisi",
        "card_out_of_stock": " ❌ non disponibile",
        "card_checked": "Controllato {ago}",
        "card_no_links": "Nessuna pagina di negozio seguita: aggiungine una con /track.",
        "never": "mai",
        "minutes_ago": "{n} min fa",
        "hours_ago": "{n} h fa",
        "days_ago": "{n} giorni fa",
        "chart_drawing": "Disegno il grafico...",
        "checking_now": "Controllo i negozi...",
        "target_ask": "Invia il prezzo a cui essere notificato (per esempio 199.99), o /salta per essere notificato a ogni ribasso. /annulla per annullare.",
        "remove_confirm": "Smettere di seguire '{product}' e cancellarne lo storico prezzi?",

        # /chart
        "command_chart": "Grafico dei prezzi e prezzi minimi/massimi di un prodotto",
        "chart_no_products": "Non segui ancora nessuna pagina di un negozio. Usa /track per aggiungerne una.",
        "chart_prompt": "Di quale prodotto vuoi vedere il grafico?\n{items}\n\n/annulla per annullare",
        "chart_empty": "Nessun prezzo registrato per '{product}' finora.",
        "chart_title": "{product}\nSeguito dal {since}. Prezzo più basso tra i negozi:",
        "chart_now": "Ora: €{price:.2f} su {shop}",
        "chart_lowest": "Minimo: €{price:.2f} su {shop} ({date})",
        "chart_highest": "Massimo: €{price:.2f} su {shop} ({date})",
        "chart_average": "Media: €{price:.2f}",
        "chart_target": "Il tuo obiettivo: €{price:.2f}",
        "chart_lowest_recent": "🔥 Prezzo più basso degli ultimi {days} giorni (o da quando è seguito)",

        # /pause & /resume
        "paused": "Notifiche in pausa. Usa /resume per riattivare.",
        "resumed": "Notifiche riattivate!",

        # /stats
        "stats_header": "Le tue statistiche:",
        "stats_products": "  Prodotti monitorati: {count}",
        "stats_channels": "  Canali monitorati: {count}",
        "stats_matches": "  Corrispondenze totali: {count}",
        "stats_top_product": "  Prodotto top: {name} ({count} corrispondenze)",
        "stats_top_channel": "  Canale top: {name} ({count} corrispondenze)",
        "stats_last_match": "  Ultima corrispondenza: {date}",

        # /list_categories
        "categories_header": "Prodotti per categoria:",
        "uncategorized": "Senza categoria",

        # Notifications (channel_listener / backfill)
        "notify_match": "'{product}' trovato in {channel}!\n{price_line}{text}{offer_line}{link_line}",
        "notify_price_line": "Prezzo trovato: {price:.2f} (obiettivo: {target:.2f})\n\n",
        "notify_offer_line": "\n\nOfferta: {url}",
        "notify_link_line": "\n\nVai al messaggio: {link}",
        "notify_backfill_match": "[Scansione] '{product}' trovato in {channel}!\n{price_line}{text}{offer_line}{link_line}",
        "notify_backfill_price_line": "{price:.2f} (obiettivo: {target:.2f})\n\n",

        # join/leave channel
        "channel_added": "Canale monitorato: {channel}",
        "channel_already_monitored": "Già monitorato: {channel}",
        "request_sent": "Richiesta inviata al proprietario del bot: {channel}. Riceverai qui la sua risposta.",
        "request_already_pending": "Hai già chiesto {channel}: la richiesta attende il proprietario.",
        "request_other_pending": "Una richiesta su {channel} attende già il proprietario.",
        "request_owner_add": "{requester} chiede di monitorare {channel}.",
        "request_owner_remove": "{requester} chiede di non monitorare più {channel}. Approvando, il tuo account uscirà dal canale.",
        "owner_only_button": "Solo il proprietario del bot decide le richieste sui canali.",
        "request_already_decided": "Questa richiesta è già stata decisa.",
        "request_still_pending": "La richiesta resta in attesa.",
        "request_approved_add": "La tua richiesta è stata approvata: {channel} ora è monitorato.",
        "request_approved_remove": "La tua richiesta è stata approvata: {channel} non è più monitorato.",
        "reject_reason_prompt": "Perché rifiuti la richiesta per {channel}? Chi l'ha fatta leggerà il motivo. /annulla per decidere più tardi.",
        "reject_reason_required": "Il motivo è obbligatorio.",
        "request_rejected": "Richiesta rifiutata: {channel}",
        "request_rejected_requester": "La tua richiesta per {channel} è stata rifiutata: {reason}",
        "requester_username": "@{name}",
        "requester_id": "utente {id}",
        "requesters_separator": ", ",
        "invite_label": "t.me/+{hash}…",
        "pending_line_add": "+ {channel}",
        "pending_line_remove": "− {channel}",
        "approve": "Approva",
        "reject": "Rifiuta",
        "channels_owner_only": "Solo il proprietario del bot sceglie i canali monitorati.",
        "folder_add_failed": "Il tuo account è entrato in {channel} ma non è riuscito ad aggiungerlo al folder «{folder}» (pieno, o mancante?): il canale non è monitorato.",
        "join_channel_failed": "Impossibile unirsi al canale. Controlla il link.",

        # /remove_channel
        "remove_channel_prompt": "Quale canale vuoi rimuovere? Inserisci il numero:\n{items}\n\n/annulla per annullare",
        "channel_removed": "Canale non più monitorato, il tuo account ne è uscito: {channel}",
        "channel_removed_not_left": "Canale non più monitorato, ma il tuo account non è riuscito a uscirne: {channel}",
        "folder_remove_failed": "Impossibile togliere {channel} dal folder «{folder}» (mancante?): è ancora monitorato.",

        # Daily summary
        "summary_header": "Riepilogo giornaliero ({count} corrispondenze):",
        "summary_product": "\n {name} ({count} corrispondenze):",
        "summary_more": "  ... e altre {count}",
    },
}


def resolve_lang(lang_code: str | None) -> str:
    """Map a Telegram lang_code to a supported language.

    Truncates to 2 chars and falls back to DEFAULT_LANGUAGE.
    """
    if not lang_code:
        return DEFAULT_LANGUAGE
    short = lang_code[:2].lower()
    if short in SUPPORTED_LANGUAGES:
        return short
    return DEFAULT_LANGUAGE


def t(key: str, lang: str, **kwargs) -> str:
    """Return translated string with variable interpolation.

    Falls back to English if language unsupported or key missing.
    """
    messages = MESSAGES.get(lang, MESSAGES[DEFAULT_LANGUAGE])
    template = messages.get(key)
    if template is None:
        template = MESSAGES[DEFAULT_LANGUAGE].get(key, key)
    if kwargs:
        return template.format(**kwargs)
    return template
