-- One site per in-scope station (four mobile operators, metropole).
select s.release_id, count(*) as stations, (select count(*) from {{ ref('site') }} x where x.release_id = s.release_id) as sites
from {{ ref('int_station_scope') }} s
group by s.release_id
having count(*) <> (select count(*) from {{ ref('site') }} x where x.release_id = s.release_id)
