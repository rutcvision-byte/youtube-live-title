import sys; sys.path.insert(0, 'scripts'); import automate as a
a.auth()
for st in ('upcoming', 'active', 'completed'):
    for b in a.broadcasts(st, 6 if st == 'completed' else 20):
        s = b['snippet']; c = b['contentDetails']
        print(st, b['id'], s['title'], 'sched', s.get('scheduledStartTime'), 'start', s.get('actualStartTime'), 'end', s.get('actualEndTime'),
              'life', b['status'].get('lifeCycleStatus'), b['status']['privacyStatus'], 'stream', c.get('boundStreamId'))
pid = a.find_playlist(a.REGULAR_PLAYLIST)
its = a.api('GET', f'/playlistItems?part=snippet&playlistId={pid}&maxResults=5')['items']
print('playlist top:', [(i['snippet']['resourceId']['videoId'], i['snippet']['title'], i['snippet']['position']) for i in its])
