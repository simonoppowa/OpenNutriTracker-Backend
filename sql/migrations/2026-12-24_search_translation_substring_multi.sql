-- Chinese food names match by the characters they contain, and a search can
-- ask several languages at once.
--
-- 1. search_food_translation, same signature and columns.
--    The text search parser splits on spaces and punctuation, and Chinese
--    has no spaces, so a Chinese name was one token and only a query equal
--    to that token matched: '番茄' did not find '番茄炒蛋'. A term holding
--    Han, kana or Hangul characters now matches as a substring instead.
--    Every other term runs the query it ran before.
--    App issue simonoppowa/OpenNutriTracker#1711.
--
-- 2. search_food_translation_multi(term, locs, max_rows), new.
--    The same search over a list of locales, so the app can look a word up
--    in the language it is written in rather than the app's. One row per
--    food: a name titled by the term first, then the order of `locs`, then
--    the shorter name. `locale` says which language matched.
--    App issue simonoppowa/OpenNutriTracker#1712.
--
-- A term with such characters is split on whitespace and punctuation, and a
-- name has to contain every piece. That split also removes LIKE's wildcards.
-- The websearch operators (quotes, `or`, a leading `-`) do not apply to it.
--
-- Cost. The substring match reads the locale's rows; no index serves it.
-- pg_trgm is not installed in production, and could not help if it were: a
-- trigram needs three characters and most Chinese food words have two.
-- Measured on a local Postgres 17.12 with synthetic data, 20,834 foods in 8
-- locales (166,672 translations): 11-13 ms for a Chinese term, about 3 ms
-- for any other term before and after, 3-8 ms for a term searched in eight
-- locales. If FDC branded (~2M foods) is ever translated to Chinese, this
-- needs an index: character bigrams in a GIN index, or PGroonga.
--
-- Safe to run at any time, and to run twice: nothing is dropped, no table or
-- view is rewritten, no index is built. Released apps get the Chinese fix
-- without an update, and do not call the new function. Apply it before the
-- app version that does; that version also works without it.
--
-- Run with:
--   psql "$SUPABASE_DB_URL" -f sql/migrations/2026-12-24_search_translation_substring_multi.sql

begin;

-- Defined first: search_food_translation calls it.
create or replace function search_food_translation_multi(
    term      text,
    locs      text[],
    max_rows  int default 100
)
returns table (food_id bigint, locale text, description text, source text, has_portion boolean)
language sql
stable
security invoker
set search_path = public, pg_temp
as $$
    with matched as (
        select ft.food_id, ft.locale, ft.description, ft.source
        from food_translation ft
        where term !~ '[\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]'
          and ft.locale = any (locs)
          and to_tsvector('simple', ft.description)
              @@ websearch_to_tsquery('simple', term)
        union all
        select ft.food_id, ft.locale, ft.description, ft.source
        from food_translation ft
        where term ~ '[\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]'
          and ft.locale = any (locs)
          -- A scalar subquery, so the patterns are built once per call and
          -- not once per row. The split removes every LIKE wildcard.
          and lower(ft.description) like all ((
              select array_agg('%' || piece || '%')
              from regexp_split_to_table(
                  lower(term),
                  '[\s!-/:-@\[-`{-~\u00b7\u3000-\u3004\u3008-\u3020\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65]+'
              ) as piece
              where piece <> ''
          )::text[])
    ),
    titled as (
        select m.*,
               lower(btrim(split_part(translate(m.description, '，', ','), ',', 1)))
                   = lower(btrim(term)) as is_title
        from matched m
    ),
    best as (
        select distinct on (t.food_id) t.*
        from titled t
        order by t.food_id, t.is_title desc,
                 array_position(locs, t.locale), length(t.description)
    )
    select b.food_id, b.locale, b.description, b.source,
           coalesce(fs.has_portion, false) as has_portion
    from best b
    left join food_summary fs on fs.food_id = b.food_id
    order by coalesce(fs.has_portion, false) desc,
             b.is_title desc,
             length(b.description),
             b.food_id
    limit greatest(max_rows, 0)
$$;

create or replace function search_food_translation(
    term      text,
    loc       text,
    max_rows  int default 100
)
returns table (food_id bigint, description text, source text, has_portion boolean)
language sql
stable
security invoker
set search_path = public, pg_temp
as $$
    -- Exactly one branch runs: each condition on the term alone is checked
    -- once, before its branch reads anything.
    (select ft.food_id, ft.description, ft.source,
            coalesce(fs.has_portion, false) as has_portion
     from food_translation ft
     left join food_summary fs on fs.food_id = ft.food_id
     where term !~ '[\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]'
       and ft.locale = loc
       and to_tsvector('simple', ft.description)
           @@ websearch_to_tsquery('simple', term)
     order by coalesce(fs.has_portion, false) desc,
              (lower(btrim(split_part(ft.description, ',', 1))) = lower(btrim(term))) desc,
              length(ft.description),
              ft.food_id
     limit greatest(max_rows, 0))
    union all
    select m.food_id, m.description, m.source, m.has_portion
    from search_food_translation_multi(term, array[loc], max_rows) m
    where term ~ '[\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\U00020000-\U0003ffff]'
$$;

-- Functions are executable by PUBLIC on creation, so the grant is only
-- meaningful after the revoke. search_food_translation keeps its grants
-- through CREATE OR REPLACE.
revoke execute on function search_food_translation_multi(text, text[], int) from public;
grant execute on function search_food_translation_multi(text, text[], int)
    to anon, authenticated, service_role;

commit;

-- Spot-check, read-only:
--   show lc_ctype;  -- not needed for the match, only to record it
--   select locale, count(*) from food_translation group by locale order by 1;
--   -- no zh rows means Chinese still finds nothing, whatever this file does
--   select count(*) from search_food_translation('鸡蛋', 'zh', 100000);
--   select count(*) from food_translation
--    where locale = 'zh' and description like '%鸡蛋%';
--   -- the two counts are equal
--   select * from search_food_translation('Kartoffel', 'de', 3);
--   -- unchanged: first "Kartoffel, NFS"
--   select * from search_food_translation_multi(
--       'Kartoffel', array['de','pl','cs','it','sk','tr'], 3);
--   explain (analyze, buffers)
--     select * from search_food_translation('鸡蛋', 'zh');
