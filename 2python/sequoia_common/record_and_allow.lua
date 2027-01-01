-- One sliding-window check-and-record, atomic in Redis (Design Doc 4.9). Shared by 2python and 1java: this file is the
-- source; 2python/sequoia_common/record_and_allow.lua is a byte-for-byte copy (a unit test compares them).
-- KEYS[1]: a sorted set, one member per recorded request, score = its time in ms.
-- ARGV[1]: now in ms, or "" for the Redis server's clock (what the services send); ARGV[2]: a member never used before;
-- then limit, window_ms for every rule (at least one). Windows are left-open, right-closed.
-- Returns {allowed (1 or 0), retry_after_ms}. A refused request is not recorded.
local key = KEYS[1]
local now = tonumber(ARGV[1])
if not now then
  local t = redis.call('TIME')
  now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
end
local longest = 0
for i = 3, #ARGV, 2 do
  longest = math.max(longest, tonumber(ARGV[i + 1]))
end
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - longest)
local retry = 0
for i = 3, #ARGV, 2 do
  local limit, window = tonumber(ARGV[i]), tonumber(ARGV[i + 1])
  local after = '(' .. (now - window)
  local count = redis.call('ZCOUNT', key, after, '+inf')
  if count >= limit then
    -- The request passes once count - limit + 1 stamps have left; the last of those leaves at stamp + window.
    local leaving = redis.call('ZRANGEBYSCORE', key, after, '+inf', 'WITHSCORES', 'LIMIT', count - limit, 1)
    retry = math.max(retry, tonumber(leaving[2]) + window - now, 1)
  end
end
if retry == 0 then
  redis.call('ZADD', key, now, ARGV[2])
end
redis.call('PEXPIRE', key, longest)
return {retry == 0 and 1 or 0, retry}
