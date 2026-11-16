-- Check: the rule book as the database sees it. Should match config/settings.yaml.
select key, value from settings order by key;
