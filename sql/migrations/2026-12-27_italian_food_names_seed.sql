-- Gives 317 everyday foods an Italian name in food_translation.
--
-- The app searches food_translation for an Italian reader and falls back to
-- the English names when that finds nothing. There was nothing to find:
-- food_translation held 20,834 rows in production on 2026-08-30 (counted in
-- 2026-08-30_measure_unit_translation_seed.sql), which is one row for each of
-- the 20,834 foods of FDC and BLS, and those are the German names. "mela",
-- "pane" and "petto di pollo" returned nothing, and "latte" returned
-- "Coffee, Latte". App issue simonoppowa/OpenNutriTracker#1701.
--
-- These names are MACHINE-PRODUCED (written by a language model, read by no
-- native speaker) and inserted as such: source = 'machine',
-- ai_generated = true. Unlike the portion labels, which the app shows only
-- once they are 'verified', a machine food name is searched and shown at
-- once, with the app's hint that it was machine-translated.
--
-- How the names were chosen:
--   * One name per food, joined on source and English description, so a
--     description that a later FDC release renames is skipped, not misnamed.
--   * The words before the first comma are the name of the food, because the
--     search and the app rank by that title: "Salmone, crudo", not
--     "Pesce, salmone, crudo". "NFS" (not further specified) is dropped.
--   * search_food_translation does not stem, so "mela" does not find "Mele".
--     Where the catalogue has two records of a food, one carries the singular
--     and the other the plural.
--   * FDC's "cooked" and "NFS" records often include fat or frying ("Fish,
--     cod, NFS" is fried cod). Pulses, vegetables and fish named "cotti",
--     "lessati" or "al vapore" point to the records without it.
--   * The app asks for the English names only when no Italian name matches.
--     So a word that is the same in both languages and already finds the
--     right foods (pizza, mozzarella, ricotta, banana, avocado, broccoli,
--     kiwi, focaccia, gnocchi) has no row here: one Italian "Mozzarella"
--     would hide 41 English ones.
--
-- Where a reviewer should look first; the food behind the name is American
-- or German and the Italian word is the nearest one, not an exact match:
--   Pecorino romano      -- FDC "Cheese, romano", which may be cow's milk
--   Parmigiano           -- FDC and BLS "Parmesan", not the PDO cheese
--   Prosciutto cotto     -- FDC "Ham"
--   Salsiccia            -- FDC "Italian sausage"
--   Panna                -- FDC "Cream, heavy", about 36% fat
--   Tonno in scatola     -- FDC canned tuna, in water; sott'olio has its own
--   Wurstel              -- FDC "Hot dog", the sausage without a bun
--   Pane comune          -- FDC "Bread, Italian, Grecian, Armenian"
--   Farina di grano tenero, Farro spelta, Scarola, Cornetto, Fette biscottate
--
-- on conflict do nothing: a name that is already there, from DeepL or from a
-- reviewer, is never overwritten. translate_all.py --target it skips the
-- foods named here and fills the other 20,517, so it can run before or after.
--
-- Safe to run at any time and twice: it only adds rows. food_summary does not
-- read this table, so no refresh is needed. To undo, before any review:
--   delete from food_translation where locale = 'it' and source = 'machine';
-- (that also deletes DeepL's Italian rows, if there are any by then).
--
-- Run with:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 \
--     -f sql/migrations/2026-12-27_italian_food_names_seed.sql

begin;

insert into food_translation (food_id, locale, description, source, ai_generated)
select f.id, 'it', v.name, 'machine', true
from (values
    -- Vegetables
    ('fdc_survey', 'Tomatoes, raw', 'Pomodoro, crudo'),
    ('bls', 'Tomato raw', 'Pomodori, crudi'),
    ('bls', 'Tomato peeled, canned', 'Pomodori pelati, in scatola'),
    ('fdc_sr_legacy', 'Tomato products, canned, puree, without salt added', 'Passata di pomodoro'),
    ('fdc_survey', 'Sun-dried tomatoes', 'Pomodori secchi'),
    ('bls', 'Tomato dried', 'Pomodoro secco'),
    ('bls', 'Potatoe unpeeled, raw', 'Patata, con buccia, cruda'),
    ('bls', 'Potatoe peeled, raw', 'Patate, sbucciate, crude'),
    ('fdc_survey', 'Potato, boiled, from fresh, peel not eaten, no added fat', 'Patate lesse'),
    ('fdc_survey', 'Potato, baked, NFS', 'Patata al forno'),
    ('fdc_survey', 'Potato, mashed, NFS', 'Purè di patate'),
    ('fdc_survey', 'Potato, french fries, NFS', 'Patatine fritte'),
    ('fdc_survey', 'Potato chips, NFS', 'Patatine in sacchetto'),
    ('fdc_survey', 'Sweet potato, NFS', 'Patata dolce'),
    ('bls', 'Batata/sweet potato, raw', 'Patate dolci, crude'),
    ('fdc_survey', 'Carrots, raw', 'Carote, crude'),
    ('bls', 'Carrot raw', 'Carota, cruda'),
    ('fdc_survey', 'Carrots, fresh, cooked, no added fat', 'Carote, cotte'),
    ('fdc_survey', 'Summer squash, green, raw', 'Zucchine, crude'),
    ('bls', 'Courgette raw', 'Zucchina, cruda'),
    ('fdc_survey', 'Eggplant, raw', 'Melanzane, crude'),
    ('bls', 'Aubergine raw', 'Melanzana, cruda'),
    ('fdc_survey', 'Onions, raw', 'Cipolla, cruda'),
    ('bls', 'Onion raw', 'Cipolle, crude'),
    ('fdc_survey', 'Onions, green, raw', 'Cipollotti, crudi'),
    ('fdc_survey', 'Leeks', 'Porri'),
    ('bls', 'Leek raw', 'Porro, crudo'),
    ('fdc_survey', 'Garlic, raw', 'Aglio, crudo'),
    ('fdc_survey', 'Spinach, raw', 'Spinaci, crudi'),
    ('fdc_survey', 'Spinach, fresh, cooked, no added fat', 'Spinaci, cotti'),
    ('fdc_survey', 'Lettuce, raw', 'Lattuga, cruda'),
    ('fdc_survey', 'Romaine lettuce, raw', 'Lattuga romana, cruda'),
    ('fdc_survey', 'Lettuce, arugula, raw', 'Rucola, cruda'),
    ('fdc_survey', 'Mixed salad greens, raw', 'Insalata mista, cruda'),
    ('fdc_survey', 'Peppers, raw, NFS', 'Peperoni, crudi'),
    ('fdc_survey', 'Peppers, sweet, red, raw', 'Peperone rosso, crudo'),
    ('fdc_survey', 'Peppers, sweet, green, raw', 'Peperone verde, crudo'),
    ('fdc_survey', 'Peppers, hot, raw', 'Peperoncino, crudo'),
    ('fdc_survey', 'Fennel bulb, raw', 'Finocchio, crudo'),
    ('bls', 'Fennel/Florence fennel, raw', 'Finocchi, crudi'),
    ('fdc_survey', 'Mushrooms, raw', 'Funghi, crudi'),
    ('bls', 'Button mushroom raw', 'Funghi champignon, crudi'),
    ('bls', 'Porcini mushroom raw', 'Funghi porcini, crudi'),
    ('bls', 'Porcini mushroom dried', 'Funghi porcini, secchi'),
    ('fdc_survey', 'Broccoli raab, raw', 'Cime di rapa, crude'),
    ('fdc_survey', 'Cauliflower, raw', 'Cavolfiore, crudo'),
    ('fdc_survey', 'Cabbage, green, raw', 'Cavolo cappuccio, crudo'),
    ('bls', 'Savoy cabbage raw', 'Verza, cruda'),
    ('fdc_survey', 'Brussels sprouts, raw', 'Cavoletti di Bruxelles, crudi'),
    ('fdc_survey', 'Asparagus, raw', 'Asparagi, crudi'),
    ('fdc_survey', 'Artichoke', 'Carciofi'),
    ('bls', 'Artichokes raw', 'Carciofo, crudo'),
    ('fdc_survey', 'Celery, raw', 'Sedano, crudo'),
    ('fdc_survey', 'Cucumber, raw', 'Cetriolo, crudo'),
    ('bls', 'Cucumber raw', 'Cetrioli, crudi'),
    ('fdc_survey', 'Green beans, raw', 'Fagiolini, crudi'),
    ('fdc_survey', 'Green beans, fresh, cooked, no added fat', 'Fagiolini, cotti'),
    ('fdc_survey', 'Winter squash, cooked, no added fat', 'Zucca, cotta'),
    ('fdc_survey', 'Winter squash, raw', 'Zucca, cruda'),
    ('fdc_survey', 'Chard, raw', 'Bietole, crude'),
    ('fdc_survey', 'Beets, raw', 'Barbabietola, cruda'),
    ('fdc_survey', 'Radish', 'Ravanelli'),
    ('fdc_survey', 'Corn, raw', 'Mais dolce, crudo'),
    ('fdc_survey', 'Olives, NFS', 'Olive'),
    ('fdc_survey', 'Basil, raw', 'Basilico, fresco'),
    ('fdc_survey', 'Parsley, raw', 'Prezzemolo, fresco'),
    ('bls', 'Endive/escarole, raw', 'Scarola, cruda'),
    -- Pulses
    ('fdc_foundation', 'Chickpeas, (garbanzo beans, bengal gram), dry', 'Ceci, secchi'),
    ('fdc_sr_legacy', 'Chickpeas (garbanzo beans, bengal gram), mature seeds, raw', 'Ceci, secchi, crudi'),
    ('fdc_survey', 'Chickpeas, from dried, no added fat', 'Ceci, cotti'),
    ('bls', 'Chick pea mature, boiled', 'Ceci, lessati'),
    ('fdc_survey', 'Chickpeas, from canned, no added fat', 'Ceci in scatola'),
    ('fdc_foundation', 'Lentils, dry', 'Lenticchie, secche'),
    ('fdc_sr_legacy', 'Lentils, raw', 'Lenticchie, secche, crude'),
    ('fdc_survey', 'Lentils, from dried, no added fat', 'Lenticchie, cotte'),
    ('bls', 'Lentil mature, canned, drained', 'Lenticchie in scatola, sgocciolate'),
    ('fdc_survey', 'Beans, from dried, NS as to type, no added fat', 'Fagioli, cotti'),
    ('fdc_sr_legacy', 'Beans, cranberry (roman), mature seeds, raw', 'Fagioli borlotti, secchi, crudi'),
    ('fdc_sr_legacy', 'Beans, cranberry (roman), mature seeds, canned', 'Fagioli borlotti in scatola'),
    ('fdc_survey', 'Beans, from canned, NS as to type, no added fat', 'Fagioli in scatola'),
    ('fdc_survey', 'White beans, from dried, no added fat', 'Fagioli bianchi, cotti'),
    ('fdc_foundation', 'Beans, cannellini, dry', 'Fagioli cannellini, secchi'),
    ('fdc_survey', 'Kidney beans, from dried, no added fat', 'Fagioli rossi, cotti'),
    ('fdc_survey', 'Black beans, from dried, no added fat', 'Fagioli neri, cotti'),
    ('fdc_survey', 'Green peas, raw', 'Piselli, crudi'),
    ('fdc_survey', 'Green peas, fresh, cooked, no added fat', 'Piselli, cotti'),
    ('bls', 'Broad bean mature, boiled', 'Fave, lessate'),
    ('fdc_sr_legacy', 'Broadbeans (fava beans), mature seeds, raw', 'Fave, secche, crude'),
    ('fdc_sr_legacy', 'Lupins, mature seeds, raw', 'Lupini, secchi, crudi'),
    ('fdc_sr_legacy', 'Soybeans, mature cooked, boiled, without salt', 'Soia, lessata'),
    -- Meat
    ('fdc_sr_legacy', 'Chicken, broiler or fryers, breast, skinless, boneless, meat only, raw', 'Petto di pollo, senza pelle, crudo'),
    ('fdc_sr_legacy', 'Chicken, broiler or fryers, breast, skinless, boneless, meat only, cooked, grilled', 'Petto di pollo, senza pelle, alla griglia'),
    ('bls', 'Chicken breast, without skin, raw', 'Petto di pollo, crudo'),
    ('fdc_survey', 'Chicken breast, sauteed, skin not eaten', 'Petto di pollo in padella, senza pelle'),
    ('fdc_survey', 'Chicken breast, stewed, skin not eaten', 'Petto di pollo, lessato, senza pelle'),
    ('fdc_survey', 'Chicken, NS as to part, stewed, skin not eaten', 'Pollo, lessato, senza pelle'),
    ('fdc_survey', 'Chicken, NS as to part, sauteed, skin not eaten', 'Pollo in padella, senza pelle'),
    ('bls', 'Chicken meat, without skin, raw', 'Pollo, senza pelle, crudo'),
    ('bls', 'Chicken thigh, with skin, raw', 'Coscia di pollo, con pelle, cruda'),
    ('fdc_survey', 'Chicken thigh, sauteed, skin not eaten', 'Cosce di pollo in padella, senza pelle'),
    ('fdc_survey', 'Turkey, NFS', 'Tacchino, cotto'),
    ('bls', 'Turkey breast, without skin, raw', 'Petto di tacchino, senza pelle, crudo'),
    ('fdc_survey', 'Beef, NFS', 'Manzo, cotto'),
    ('fdc_survey', 'Beef, ground, raw', 'Macinato di manzo, crudo'),
    ('fdc_survey', 'Beef, ground', 'Carne macinata di manzo, cotta'),
    ('fdc_survey', 'Beef, steak, NFS', 'Bistecca di manzo, cotta'),
    ('bls', 'Beef muscle meat, raw', 'Manzo, magro, crudo'),
    ('fdc_survey', 'Veal, chop', 'Cotoletta di vitello, cotta'),
    ('bls', 'Veal muscle meat, raw', 'Vitello, magro, crudo'),
    ('bls', 'Veal liver, raw', 'Fegato di vitello, crudo'),
    ('fdc_survey', 'Pork, NFS', 'Maiale, cotto'),
    ('bls', 'Pork muscle meat, raw', 'Maiale, magro, crudo'),
    ('bls', 'Pork chop (loin) raw', 'Braciola di maiale, cruda'),
    ('fdc_survey', 'Pork, tenderloin', 'Filetto di maiale, cotto'),
    ('bls', 'Lamb muscle meat, raw', 'Agnello, magro, crudo'),
    ('fdc_survey', 'Rabbit', 'Coniglio, cotto'),
    ('bls', 'Domestic rabbit meat, raw', 'Coniglio, crudo'),
    ('fdc_survey', 'Ham, prosciutto', 'Prosciutto crudo'),
    ('bls', 'Parma ham', 'Prosciutto crudo di Parma'),
    ('fdc_survey', 'Ham', 'Prosciutto cotto'),
    ('fdc_survey', 'Ham, prepackaged or deli, luncheon meat', 'Prosciutto cotto, affettato'),
    ('fdc_survey', 'Italian sausage', 'Salsiccia, cotta'),
    ('fdc_survey', 'Pork sausage', 'Salsicce di maiale, cotte'),
    ('fdc_survey', 'Hot dog, NFS', 'Wurstel'),
    ('fdc_survey', 'Salami, NFS', 'Salame'),
    ('fdc_survey', 'Bacon, NS as to type of meat, cooked', 'Pancetta affumicata, cotta'),
    ('bls', 'Pork belly (untrimmed) raw', 'Pancetta di maiale, fresca, cruda'),
    -- Fish
    ('fdc_survey', 'Fish, raw', 'Pesce, crudo'),
    ('fdc_survey', 'Fish, cod, steamed', 'Merluzzo, al vapore'),
    ('fdc_survey', 'Fish, cod, grilled', 'Merluzzo, alla griglia'),
    ('bls', 'Cod raw', 'Merluzzo, crudo'),
    ('fdc_survey', 'Fish, salmon, raw', 'Salmone, crudo'),
    ('fdc_survey', 'Fish, salmon, steamed', 'Salmone, al vapore'),
    ('fdc_survey', 'Fish, salmon, grilled', 'Salmone, alla griglia'),
    ('fdc_survey', 'Fish, salmon, smoked', 'Salmone affumicato'),
    ('fdc_survey', 'Fish, tuna, raw', 'Tonno, crudo'),
    ('fdc_survey', 'Fish, tuna, canned', 'Tonno in scatola'),
    ('fdc_sr_legacy', 'Fish, tuna, light, canned in oil, drained solids', 'Tonno sott''olio, sgocciolato'),
    ('fdc_sr_legacy', 'Fish, tuna, light, canned in water, without salt, drained solids', 'Tonno al naturale, sgocciolato'),
    ('fdc_survey', 'Shrimp, steamed or boiled', 'Gamberi, lessati'),
    ('bls', 'Common shrimp raw', 'Gamberetti, crudi'),
    ('fdc_survey', 'Fish, anchovy', 'Acciughe'),
    ('bls', 'Anchovy raw', 'Alici (acciughe), crude'),
    ('fdc_survey', 'Fish, sardines, canned', 'Sardine in scatola'),
    ('bls', 'Sardine raw', 'Sarde, crude'),
    ('fdc_survey', 'Fish, trout, steamed', 'Trota, al vapore'),
    ('fdc_survey', 'Fish, mackerel, grilled', 'Sgombro, alla griglia'),
    ('fdc_survey', 'Mussels', 'Cozze, cotte'),
    ('fdc_survey', 'Clams, raw', 'Vongole, crude'),
    ('bls', 'Common cuttlefish raw', 'Seppia, cruda'),
    ('fdc_sr_legacy', 'Mollusks, octopus, common, raw', 'Polpo, crudo'),
    ('fdc_sr_legacy', 'Mollusks, octopus, common, cooked, moist heat', 'Polpo, lessato'),
    ('bls', 'Swordfish raw', 'Pesce spada, crudo'),
    -- Bread, flour, cereals
    ('fdc_survey', 'Bread, NS as to major flour', 'Pane'),
    ('fdc_survey', 'Bread, white', 'Pane bianco'),
    ('fdc_survey', 'Bread, whole wheat', 'Pane integrale'),
    ('fdc_survey', 'Bread, Italian, Grecian, Armenian', 'Pane comune, tipo italiano'),
    ('fdc_survey', 'Bread, rye', 'Pane di segale'),
    ('fdc_survey', 'Bread, multigrain', 'Pane ai cereali'),
    ('fdc_survey', 'Bread, white, toasted', 'Pane bianco, tostato'),
    ('fdc_survey', 'Roll, white, soft', 'Panino, morbido'),
    ('fdc_survey', 'Breadsticks, hard, NFS', 'Grissini'),
    ('fdc_survey', 'Zwieback toast', 'Fette biscottate'),
    ('fdc_survey', 'Croissant', 'Cornetto'),
    ('fdc_survey', 'Cookie, NFS', 'Biscotti'),
    ('fdc_sr_legacy', 'Wheat flour, white, all-purpose, unenriched', 'Farina di grano tenero'),
    ('fdc_sr_legacy', 'Wheat flour, whole-grain, soft wheat', 'Farina integrale di grano tenero'),
    ('fdc_sr_legacy', 'Semolina, unenriched', 'Semola di grano duro'),
    ('bls', 'Maize semolina', 'Farina di mais per polenta'),
    ('bls', 'Maize semolina, boiled', 'Polenta, cotta'),
    ('fdc_survey', 'Oats, raw', 'Avena, fiocchi, crudi'),
    ('bls', 'Oat flakes', 'Fiocchi d''avena'),
    ('fdc_survey', 'Oatmeal, regular or quick, made with water, no added fat', 'Fiocchi d''avena, cotti in acqua'),
    ('fdc_sr_legacy', 'Barley, pearled, cooked', 'Orzo perlato, cotto'),
    ('fdc_sr_legacy', 'Barley, pearled, raw', 'Orzo perlato, crudo'),
    ('fdc_sr_legacy', 'Spelt, uncooked', 'Farro spelta, crudo'),
    ('fdc_sr_legacy', 'Spelt, cooked', 'Farro spelta, cotto'),
    -- Pasta and rice
    ('fdc_survey', 'Pasta, cooked', 'Pasta, cotta'),
    ('fdc_sr_legacy', 'Pasta, dry, unenriched', 'Pasta secca, cruda'),
    ('fdc_survey', 'Pasta, whole grain, cooked', 'Pasta integrale, cotta'),
    ('bls', 'Wholemeal pasta egg-free, raw', 'Pasta integrale, secca, cruda'),
    ('fdc_survey', 'Pasta, gluten free', 'Pasta senza glutine, cotta'),
    ('fdc_survey', 'Pasta, vegetable, cooked', 'Pasta alle verdure, cotta'),
    ('fdc_survey', 'Pasta with tomato-based sauce, home recipe', 'Pasta al pomodoro'),
    ('fdc_survey', 'Pasta with tomato-based sauce, cheese and meat', 'Pasta al ragù con formaggio'),
    ('fdc_survey', 'Pasta with cream sauce, home recipe', 'Pasta alla panna'),
    ('fdc_survey', 'Pasta with vegetables, no sauce or dressing', 'Pasta con verdure, senza condimento'),
    ('bls', 'Pasta egg-free, raw', 'Pasta di semola (spaghetti o penne), cruda'),
    ('bls', 'Pasta egg-free, boiled', 'Pasta di semola (spaghetti o penne), cotta'),
    ('bls', 'Egg pasta raw', 'Pasta all''uovo, cruda'),
    ('bls', 'Egg pasta boiled', 'Pasta all''uovo, cotta'),
    ('fdc_survey', 'Lasagna with meat', 'Lasagne con carne'),
    ('fdc_survey', 'Rice, cooked, NFS', 'Riso, cotto'),
    ('fdc_survey', 'Rice, white, cooked, no added fat', 'Riso bianco, cotto, senza grassi aggiunti'),
    ('fdc_survey', 'Rice, brown, cooked, no added fat', 'Riso integrale, cotto, senza grassi aggiunti'),
    ('bls', 'White rice raw', 'Riso bianco, crudo'),
    ('bls', 'Brown rice raw', 'Riso integrale, crudo'),
    -- Cheese, milk, eggs
    ('fdc_survey', 'Cheese, NFS', 'Formaggio'),
    ('fdc_survey', 'Cheese, Parmesan, hard', 'Parmigiano'),
    ('fdc_survey', 'Cheese, Parmesan, dry grated', 'Parmigiano grattugiato'),
    ('bls', 'Parmesan cheese min. 30 % fat in dry matter', 'Parmigiano, minimo 30% di grassi sulla sostanza secca'),
    ('fdc_sr_legacy', 'Cheese, romano', 'Pecorino romano'),
    ('bls', 'Gorgonzola cheese min. 48 % fat in dry matter', 'Gorgonzola, minimo 48% di grassi sulla sostanza secca'),
    ('bls', 'Mascarpone min. 80 % fat in dry matter', 'Mascarpone, minimo 80% di grassi sulla sostanza secca'),
    ('fdc_survey', 'Cheese, goat', 'Formaggio di capra'),
    ('fdc_survey', 'Cream cheese, regular, plain', 'Formaggio spalmabile'),
    ('fdc_survey', 'Cheese, cottage, NFS', 'Fiocchi di latte'),
    ('fdc_survey', 'Milk, NFS', 'Latte'),
    ('fdc_survey', 'Milk, whole', 'Latte intero'),
    ('fdc_survey', 'Milk, reduced fat (2%)', 'Latte parzialmente scremato'),
    ('fdc_survey', 'Milk, fat free (skim)', 'Latte scremato'),
    ('fdc_survey', 'Milk, lactose free, whole', 'Latte senza lattosio, intero'),
    ('fdc_survey', 'Soy milk, unsweetened', 'Bevanda di soia (latte di soia), non zuccherata'),
    ('fdc_survey', 'Oat milk', 'Bevanda di avena (latte di avena)'),
    ('fdc_survey', 'Almond milk, unsweetened', 'Bevanda di mandorla (latte di mandorla), non zuccherata'),
    ('fdc_survey', 'Almond milk, NFS', 'Bevanda di mandorle (latte di mandorle)'),
    ('fdc_survey', 'Coffee, Latte', 'Caffè latte'),
    ('fdc_survey', 'Yogurt, NFS', 'Yogurt'),
    ('fdc_survey', 'Yogurt, whole milk, plain', 'Yogurt intero, bianco'),
    ('fdc_survey', 'Yogurt, low fat milk, plain', 'Yogurt parzialmente scremato, bianco'),
    ('fdc_survey', 'Yogurt, nonfat milk, plain', 'Yogurt magro, bianco'),
    ('fdc_survey', 'Yogurt, whole milk, fruit', 'Yogurt intero, alla frutta'),
    ('fdc_survey', 'Yogurt, low fat milk, fruit', 'Yogurt parzialmente scremato, alla frutta'),
    ('fdc_survey', 'Yogurt, nonfat milk, fruit', 'Yogurt magro, alla frutta'),
    ('fdc_survey', 'Yogurt, Greek, whole milk, plain', 'Yogurt greco intero, bianco'),
    ('fdc_survey', 'Yogurt, Greek, low fat milk, plain', 'Yogurt greco parzialmente scremato, bianco'),
    ('fdc_survey', 'Yogurt, Greek, nonfat milk, plain', 'Yogurt greco magro, bianco'),
    ('fdc_survey', 'Yogurt, Greek, whole milk, fruit', 'Yogurt greco intero, alla frutta'),
    ('fdc_survey', 'Yogurt, Greek, nonfat milk, fruit', 'Yogurt greco magro, alla frutta'),
    ('fdc_survey', 'Yogurt, soy', 'Yogurt di soia'),
    ('fdc_survey', 'Yogurt, liquid', 'Yogurt da bere'),
    ('fdc_survey', 'Cream, heavy', 'Panna'),
    ('fdc_survey', 'Cream, whipped', 'Panna montata'),
    ('fdc_survey', 'Butter, NFS', 'Burro'),
    ('fdc_survey', 'Egg, whole, raw', 'Uovo intero, crudo'),
    ('bls', 'Chicken egg raw', 'Uova di gallina, crude'),
    ('fdc_survey', 'Egg, whole, boiled or poached', 'Uovo sodo o in camicia'),
    ('fdc_survey', 'Egg, whole, fried with oil', 'Uovo fritto, con olio'),
    ('fdc_survey', 'Egg, whole, fried no added fat', 'Uova al tegamino, senza grassi aggiunti'),
    ('fdc_survey', 'Egg omelet or scrambled egg, NS as to fat', 'Frittata o uova strapazzate'),
    ('fdc_survey', 'Egg, white only, raw', 'Albume d''uovo, crudo'),
    ('fdc_survey', 'Egg, yolk only, raw', 'Tuorlo d''uovo, crudo'),
    -- Fruit
    ('fdc_survey', 'Apple, raw', 'Mela, cruda'),
    ('bls', 'Apple raw', 'Mele, crude'),
    ('bls', 'Banana raw', 'Banane, crude'),
    ('fdc_survey', 'Orange, raw', 'Arancia, cruda'),
    ('bls', 'Orange raw', 'Arance, crude'),
    ('fdc_survey', 'Orange juice, 100%, NFS', 'Succo d''arancia, 100%'),
    ('fdc_survey', 'Pear, raw', 'Pera, cruda'),
    ('bls', 'Pear raw', 'Pere, crude'),
    ('fdc_survey', 'Peach, raw', 'Pesca, cruda'),
    ('bls', 'Peach raw', 'Pesche, crude'),
    ('fdc_survey', 'Strawberries, raw', 'Fragole, crude'),
    ('bls', 'Strawberry raw', 'Fragola, cruda'),
    ('fdc_survey', 'Grapes, raw', 'Uva, cruda'),
    ('fdc_survey', 'Raisins', 'Uvetta'),
    ('fdc_survey', 'Lemon, raw', 'Limone, crudo'),
    ('bls', 'Lemon raw', 'Limoni, crudi'),
    ('fdc_survey', 'Apricot, raw', 'Albicocca, cruda'),
    ('bls', 'Apricot raw', 'Albicocche, crude'),
    ('fdc_survey', 'Cherries, raw', 'Ciliegie, crude'),
    ('fdc_survey', 'Watermelon, raw', 'Anguria, cruda'),
    ('fdc_survey', 'Cantaloupe, raw', 'Melone, crudo'),
    ('fdc_survey', 'Pineapple, raw', 'Ananas, crudo'),
    ('fdc_survey', 'Grapefruit, raw', 'Pompelmo, crudo'),
    ('fdc_survey', 'Nectarine, raw', 'Nettarine, crude'),
    ('bls', 'Mandarin raw', 'Mandarini, crudi'),
    ('fdc_survey', 'Fig, raw', 'Fichi, crudi'),
    ('bls', 'Fig dried', 'Fichi secchi'),
    ('fdc_survey', 'Plum, raw', 'Prugne, crude'),
    ('bls', 'Plum raw', 'Prugna, cruda'),
    ('fdc_survey', 'Prune, dried', 'Prugne secche'),
    ('fdc_survey', 'Date', 'Datteri'),
    ('fdc_survey', 'Coconut, fresh', 'Cocco, fresco'),
    ('fdc_survey', 'Blueberries, raw', 'Mirtilli, crudi'),
    ('fdc_survey', 'Raspberries, raw', 'Lamponi, crudi'),
    ('fdc_survey', 'Pomegranate, raw', 'Melograno, crudo'),
    ('fdc_survey', 'Persimmon, raw', 'Cachi, crudi'),
    -- Nuts
    ('fdc_survey', 'Walnuts, excluding honey roasted', 'Noci'),
    ('bls', 'Walnut', 'Noce'),
    ('fdc_survey', 'Almonds, NFS', 'Mandorle'),
    ('fdc_survey', 'Hazelnuts', 'Nocciole'),
    ('fdc_survey', 'Pistachio nuts, NFS', 'Pistacchi'),
    ('fdc_survey', 'Pine nuts', 'Pinoli'),
    ('fdc_survey', 'Peanuts, NFS', 'Arachidi'),
    ('fdc_survey', 'Cashews, NFS', 'Anacardi'),
    ('fdc_survey', 'Chestnuts', 'Castagne'),
    -- Oils, sugar, drinks, pantry
    ('fdc_survey', 'Olive oil', 'Olio d''oliva'),
    ('fdc_sr_legacy', 'Oil, olive, salad or cooking', 'Olio di oliva'),
    ('bls', 'Olive oil', 'Olio d''oliva (anche extravergine)'),
    ('fdc_survey', 'Sunflower oil', 'Olio di semi di girasole'),
    ('fdc_survey', 'Vegetable oil, NFS', 'Olio di semi'),
    ('fdc_survey', 'Sugar, NFS', 'Zucchero'),
    ('fdc_sr_legacy', 'Sugars, granulated', 'Zucchero bianco, semolato'),
    ('fdc_survey', 'Honey', 'Miele'),
    ('fdc_survey', 'Jam', 'Marmellata (confettura)'),
    ('fdc_sr_legacy', 'Salt, table', 'Sale da cucina'),
    ('fdc_survey', 'Lard', 'Strutto'),
    ('fdc_survey', 'Mayonnaise, regular', 'Maionese'),
    ('fdc_survey', 'Yeast', 'Lievito'),
    ('fdc_survey', 'Vinegar', 'Aceto'),
    ('fdc_survey', 'Spaghetti sauce', 'Sugo di pomodoro per pasta'),
    ('fdc_survey', 'Coffee, brewed', 'Caffè filtro'),
    ('fdc_survey', 'Coffee, espresso', 'Caffè espresso'),
    ('fdc_survey', 'Water, NFS', 'Acqua'),
    ('fdc_survey', 'Tea, hot, leaf, black', 'Tè nero, in infusione'),
    ('fdc_survey', 'Tea, hot, leaf, green', 'Tè verde, in infusione'),
    ('fdc_survey', 'Beer', 'Birra'),
    ('fdc_survey', 'Wine, red', 'Vino rosso'),
    ('fdc_survey', 'Wine, white', 'Vino bianco'),
    ('fdc_survey', 'Chocolate candy', 'Cioccolato'),
    ('bls', 'Dark chocolate', 'Cioccolato fondente'),
    ('bls', 'Milk chocolate', 'Cioccolato al latte'),
    ('fdc_survey', 'Chocolate hazelnut spread', 'Crema spalmabile alle nocciole e cacao'),
    ('bls', 'Cocoa powder strongly deoiled', 'Cacao amaro in polvere, magro'),
    ('fdc_survey', 'Ice cream, NFS', 'Gelato'),
    ('fdc_survey', 'Tiramisu', 'Tiramisù')
) as v(source, description, name)
join food f on f.source = v.source and f.description = v.description
on conflict (food_id, locale) do nothing;

commit;

-- Spot-check, read-only:
--   select source, count(*) from food_translation where locale = 'it' group by 1;
--   -- machine 317, if the table held no Italian rows before
--   select description from search_food_translation('petto di pollo', 'it', 3);
--   select description from search_food_translation('ceci secchi', 'it', 3);
