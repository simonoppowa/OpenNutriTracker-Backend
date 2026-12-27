-- ============================================================
-- Adds nutrients 25-42 to foods that are already in the database.
--
-- For a database that is in use. import_fdc.sql and import_fdc.py would
-- load them too, but they first empty `food` with CASCADE, and that also
-- deletes every translation, alias, tag and reviewed portion label.
--
-- Needs sql/migrations/2026-12-27_extended_nutrients.sql.
-- Run once per source, from the folder with its converted CSVs:
--   cd scripts/out/fdc
--   psql "$SUPABASE_DB_URL" -f ../../../sql/import_extended_nutrients.sql
--   cd ../bls
--   psql "$SUPABASE_DB_URL" -f ../../../sql/import_extended_nutrients.sql
--
-- * Reads food.csv and food_nutrient.csv, writes only food_nutrient rows
--   with an id above 24. Foods are matched by source and source_code;
--   foods that are only in the CSV are skipped, not added.
-- * Can be repeated, also with a newer FDC release: the foods in the CSV
--   get its values, and a value it no longer has is removed. All or
--   nothing. For a newer BLS release use import_bls.sql: its row ids
--   follow the file order, so a food that is gone can block one here.
-- * Search keeps working meanwhile. No refresh: food_summary holds only
--   nutrients 1-24.
-- * \copy runs client-side: use psql with the session pooler (port 5432),
--   not the dashboard SQL Editor.
-- ============================================================

\set ON_ERROR_STOP on
\timing on

begin;

create temp table csv_food          (like food)          on commit drop;
create temp table csv_food_nutrient (like food_nutrient) on commit drop;

\copy csv_food          from 'food.csv'          with (format csv, header true)
\copy csv_food_nutrient from 'food_nutrient.csv' with (format csv, header true)

delete from csv_food_nutrient where nutrient_id <= 24;

create temp table matched on commit drop as
select c.id as csv_id, f.id as food_id
from csv_food c
join food f using (source, source_code);

analyze csv_food_nutrient;
analyze matched;

do $$
begin
    if (select count(*) from nutrient where id between 25 and 42) < 18 then
        raise exception 'nutrients 25-42 missing: run '
            'sql/migrations/2026-12-27_extended_nutrients.sql first';
    end if;
    if not exists (select 1 from csv_food_nutrient) then
        raise exception 'food_nutrient.csv has no nutrient above 24: '
            'convert the source again with the current converter';
    end if;
    if not exists (select 1 from matched) then
        raise exception 'none of the foods in food.csv is in the database';
    end if;
end $$;

delete from food_nutrient fn
using matched m
where fn.food_id = m.food_id
  and fn.nutrient_id in (select nutrient_id from csv_food_nutrient);

insert into food_nutrient (id, food_id, nutrient_id, amount, origin,
                           reference, data_points, min, max)
select c.id, m.food_id, c.nutrient_id, c.amount, c.origin,
       c.reference, c.data_points, c.min, c.max
from csv_food_nutrient c
join matched m on m.csv_id = c.food_id;

commit;

analyze food_nutrient;

-- ---- Sanity checks -------------------------------------------
select f.source,
       count(*)                   as extended_rows,
       count(distinct fn.food_id) as foods
from food_nutrient fn
join food f on f.id = fn.food_id
where fn.nutrient_id > 24
group by f.source
order by f.source;

select pg_size_pretty(pg_total_relation_size('food_nutrient')) as food_nutrient,
       pg_size_pretty(pg_database_size(current_database()))    as database;
