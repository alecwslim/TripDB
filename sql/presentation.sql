-- TripDB: three presentation queries
-- Run USE first, then one query at a time.
-- Query 3 includes its required before/after index comparison.
USE tripdb;

-- 1. Which museums or parks are nearest to Los Angeles?
SELECT a.name AS attraction, a.environment, da.distance_km
FROM contains da
JOIN destinations d ON da.destination_id = d.destination_id
JOIN attractions a ON da.attraction_id = a.attraction_id
WHERE d.name = 'Los Angeles' AND d.country_code = 'US'
  AND EXISTS (
      SELECT 1
      FROM classified_as ac
      JOIN categories c ON ac.category_id = c.category_id
      WHERE ac.attraction_id = a.attraction_id
        AND c.category_name IN ('Museums', 'Parks')
  )
ORDER BY da.distance_km, a.attraction_id
LIMIT 8;

-- 2. Which interests have the most indoor attractions near Paris?
SELECT c.category_name AS interest,
       COUNT(DISTINCT a.attraction_id) AS attractions,
       ROUND(AVG(da.distance_km), 2) AS average_distance_km
FROM contains da
JOIN destinations d ON da.destination_id = d.destination_id
JOIN attractions a ON da.attraction_id = a.attraction_id
JOIN classified_as ac ON a.attraction_id = ac.attraction_id
JOIN categories c ON ac.category_id = c.category_id
WHERE d.name = 'Paris' AND d.country_code = 'FR'
  AND a.environment = 'indoor'
GROUP BY c.category_id, c.category_name
ORDER BY attractions DESC, c.category_name;

-- 3. If it rains, which indoor attractions are closest to the center of Paris?
SELECT a.name AS attraction, da.distance_km, a.estimated_visit_minutes
FROM contains AS da
JOIN attractions AS a ON a.attraction_id = da.attraction_id
WHERE da.destination_id = (
    SELECT destination_id
    FROM destinations
    WHERE country_code = 'FR' AND name = 'Paris'
    ORDER BY population DESC, destination_id
    LIMIT 1
)
  AND a.environment = 'indoor'
ORDER BY da.distance_km, da.attraction_id;

-- 3a. BEFORE: show the five-row result grid before adding the demo index.
SELECT a.name AS attraction, da.distance_km, a.estimated_visit_minutes
FROM contains AS da
JOIN attractions AS a ON a.attraction_id = da.attraction_id
WHERE da.destination_id = (
    SELECT destination_id
    FROM destinations
    WHERE country_code = 'FR' AND name = 'Paris'
    ORDER BY population DESC, destination_id
)
  AND a.environment = 'indoor'
ORDER BY da.distance_km, da.attraction_id;

-- 3b. Add the index
CREATE INDEX presentation_nearby_distance
ON contains(destination_id, distance_km, attraction_id);
ANALYZE TABLE contains;

-- 3c. AFTER: show the same five-row result grid after adding the demo index.
SELECT a.name AS attraction, da.distance_km, a.estimated_visit_minutes
FROM contains AS da
JOIN attractions AS a ON a.attraction_id = da.attraction_id
WHERE da.destination_id = (
    SELECT destination_id
    FROM destinations
    WHERE country_code = 'FR' AND name = 'Paris'
    ORDER BY population DESC, destination_id
)
  AND a.environment = 'indoor'
ORDER BY da.distance_km, da.attraction_id;

-- 3d. Cleanup: drop only the demo index; the app's permanent indexes stay installed.
DROP INDEX presentation_nearby_distance ON contains;
SHOW INDEX FROM contains WHERE Key_name = 'presentation_nearby_distance';

-- Recorded EXPLAIN ANALYZE plans (Q&A only):
-- output/benchmarks/presentation_paris_indoor.json

-- 4. BONUS: actual TripDB destination search for "Paris" in France.
-- 4a. BEFORE: ignore the existing index for this SELECT only. No schema change.
SELECT *
FROM destinations IGNORE INDEX (idx_destinations_country_name)
WHERE name LIKE 'Paris%' ESCAPE '!' AND country_code = 'FR'
ORDER BY name, destination_id LIMIT 100;

-- 4b. AFTER: run the normal app query with the existing index available.
-- Same 25 destination rows. No cleanup needed.
SELECT *
FROM destinations
WHERE name LIKE 'Paris%' ESCAPE '!' AND country_code = 'FR'
ORDER BY name, destination_id LIMIT 100;
