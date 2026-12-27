-- Adds 18 nutrients: vitamins B1, B2, B5, folate, E and K1, copper,
-- manganese, selenium, choline, omega-3 (ALA, EPA, DHA), omega-6 (LA),
-- undifferentiated 18:3 and 18:2, caffeine and alcohol.
-- App issue simonoppowa/OpenNutriTracker#1624, step 2.
--
-- What changes: 18 rows in nutrient (ids 25-42), 33 rows in
-- nutrient_mapping, one new function. The amounts come afterwards with
-- sql/import_extended_nutrients.sql; until then the function returns no
-- rows.
--
-- What does not change: food_summary, its indexes and every function a
-- released app calls. Nothing is dropped or recreated and the view is not
-- locked, so search keeps answering while this runs, and no refresh is
-- needed. That is why the nutrients are not columns of food_summary: every
-- search returns up to a hundred whole rows of it, and adding a column
-- means dropping the view and the functions that return it.
--
-- Can be run twice. If one of the ids or source codes is already taken by
-- something else, it stops and changes nothing.
--
-- Run with:
--   psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 \
--     -f sql/migrations/2026-12-27_extended_nutrients.sql
--
-- To undo it, amounts included (first make sure no released app version
-- calls the function):
--   begin;
--   drop function extended_nutrients_by_food_ids(bigint[]);
--   delete from food_nutrient    where nutrient_id between 25 and 42;
--   delete from nutrient_mapping where nutrient_id between 25 and 42;
--   delete from nutrient         where id between 25 and 42;
--   commit;
--   vacuum (analyze) food_nutrient;

begin;

create temp table new_nutrient (id int, name text, unit_name text, rank numeric)
    on commit drop;
insert into new_nutrient values
    (25, 'Thiamin (B1)', 'MG', 250),
    (26, 'Riboflavin (B2)', 'MG', 260),
    (27, 'Pantothenic acid (B5)', 'MG', 270),
    (28, 'Folate (DFE)', 'UG', 280),
    (29, 'Vitamin E (alpha-tocopherol)', 'MG', 290),
    (30, 'Vitamin K1 (phylloquinone)', 'UG', 300),
    (31, 'Copper', 'MG', 310),
    (32, 'Manganese', 'MG', 320),
    (33, 'Selenium', 'UG', 330),
    (34, 'Choline', 'MG', 340),
    (35, 'Omega-3 ALA (18:3 n-3)', 'G', 350),
    (36, 'Omega-3 EPA (20:5 n-3)', 'G', 360),
    (37, 'Omega-3 DHA (22:6 n-3)', 'G', 370),
    (38, 'Omega-6 LA (18:2 n-6)', 'G', 380),
    (39, '18:3, undifferentiated', 'G', 390),
    (40, '18:2, undifferentiated', 'G', 400),
    (41, 'Caffeine', 'MG', 410),
    (42, 'Alcohol', 'G', 420);

create temp table new_mapping (source text, code text, nutrient_id int,
                               unit_factor numeric) on commit drop;
insert into new_mapping values
    ('fdc', '1165', 25, 1),
    ('fdc', '1166', 26, 1),
    ('fdc', '1170', 27, 1),
    ('fdc', '1190', 28, 1),
    ('fdc', '1109', 29, 1),
    ('fdc', '1185', 30, 1),
    ('fdc', '1098', 31, 1),
    ('fdc', '1101', 32, 1),
    ('fdc', '1103', 33, 1),
    ('fdc', '1180', 34, 1),
    ('fdc', '1404', 35, 1),
    ('fdc', '1278', 36, 1),
    ('fdc', '2023', 36, 1),
    ('fdc', '1272', 37, 1),
    ('fdc', '2025', 37, 1),
    ('fdc', '1316', 38, 1),
    ('fdc', '1270', 39, 1),
    ('fdc', '1269', 40, 1),
    ('fdc', '1057', 41, 1),
    ('fdc', '1018', 42, 1),
    ('bls', 'THIA', 25, 1),
    ('bls', 'RIBF', 26, 1),
    ('bls', 'PANTAC', 27, 1),
    ('bls', 'FOL', 28, 1),
    ('bls', 'VITE', 29, 1),
    ('bls', 'VITK1', 30, 1),
    ('bls', 'CU', 31, 0.001),
    ('bls', 'MN', 32, 0.001),
    ('bls', 'F18:3CN3', 35, 1),
    ('bls', 'F20:5CN3', 36, 1),
    ('bls', 'F22:6CN3', 37, 1),
    ('bls', 'F18:2CN6', 38, 1),
    ('bls', 'ALC', 42, 1);

do $$
declare taken text;
begin
    select string_agg(format('nutrient %s is "%s" (%s)', n.id, n.name, n.unit_name), ', ')
      into taken
      from nutrient n join new_nutrient w using (id)
     where (n.name, n.unit_name) is distinct from (w.name, w.unit_name);
    if taken is not null then
        raise exception 'nutrient ids already in use: %', taken;
    end if;

    select string_agg(format('%s %s -> %s', m.source, m.source_component_code, m.nutrient_id), ', ')
      into taken
      from nutrient_mapping m
      join new_mapping w on w.source = m.source and w.code = m.source_component_code
     where (m.nutrient_id, m.unit_factor) is distinct from (w.nutrient_id, w.unit_factor);
    if taken is not null then
        raise exception 'source codes already mapped to something else: %', taken;
    end if;
end $$;

insert into nutrient (id, name, unit_name, rank)
select * from new_nutrient on conflict (id) do nothing;

insert into nutrient_mapping (source, source_component_code, nutrient_id, unit_factor)
select * from new_mapping on conflict (source, source_component_code) do nothing;

-- One row per food that has at least one of the values, NULL where the
-- source has none. No row at all means none is known; it never means 0.
create or replace function extended_nutrients_by_food_ids(ids bigint[])
returns table (
    food_id                    bigint,
    thiamin_100                numeric,
    riboflavin_100             numeric,
    pantothenic_acid_100       numeric,
    folate_dfe_100             numeric,
    vitamin_e_100              numeric,
    vitamin_k1_100             numeric,
    copper_100                 numeric,
    manganese_100              numeric,
    selenium_100               numeric,
    choline_100                numeric,
    omega3_ala_100             numeric,
    omega3_epa_100             numeric,
    omega3_dha_100             numeric,
    omega6_la_100              numeric,
    undifferentiated_18_3_100  numeric,
    undifferentiated_18_2_100  numeric,
    caffeine_100               numeric,
    alcohol_100                numeric
)
language sql
stable
security invoker
set search_path = public, pg_temp
as $$
    select
        fn.food_id,
        max(fn.amount) filter (where fn.nutrient_id = 25),
        max(fn.amount) filter (where fn.nutrient_id = 26),
        max(fn.amount) filter (where fn.nutrient_id = 27),
        max(fn.amount) filter (where fn.nutrient_id = 28),
        max(fn.amount) filter (where fn.nutrient_id = 29),
        max(fn.amount) filter (where fn.nutrient_id = 30),
        max(fn.amount) filter (where fn.nutrient_id = 31),
        max(fn.amount) filter (where fn.nutrient_id = 32),
        max(fn.amount) filter (where fn.nutrient_id = 33),
        max(fn.amount) filter (where fn.nutrient_id = 34),
        max(fn.amount) filter (where fn.nutrient_id = 35),
        max(fn.amount) filter (where fn.nutrient_id = 36),
        max(fn.amount) filter (where fn.nutrient_id = 37),
        max(fn.amount) filter (where fn.nutrient_id = 38),
        max(fn.amount) filter (where fn.nutrient_id = 39),
        max(fn.amount) filter (where fn.nutrient_id = 40),
        max(fn.amount) filter (where fn.nutrient_id = 41),
        max(fn.amount) filter (where fn.nutrient_id = 42)
    from food_nutrient fn
    where fn.food_id = any (ids)
      and fn.nutrient_id between 25 and 42
    group by fn.food_id
$$;

-- service_role is named because a function created here gets it only through
-- the project's default privileges.
revoke execute on function extended_nutrients_by_food_ids(bigint[]) from public;
grant execute on function extended_nutrients_by_food_ids(bigint[])
    to anon, authenticated, service_role;

commit;

-- Spot-check after the import (values per 100 g):
--   select * from extended_nutrients_by_food_ids(array[2706284]);
--   -- Fish, salmon, raw: vitamin_e_100 2.76, omega3_epa_100 0.692,
--   -- omega3_dha_100 0.911, omega3_ala_100 NULL, undifferentiated_18_3_100 0.137
