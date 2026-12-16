import sys; sys.path.insert(0, 'scripts'); import automate as a
a.auth()
VID = 'u9uIaCHIUrA'
items = a.api('GET', f'/liveBroadcasts?part=snippet,status&id={VID}').get('items', [])
assert items and items[0]['snippet']['title'] == '2026. 12. 18. (금) 새벽기도' and items[0]['status']['lifeCycleStatus'] in ('ready', 'created'), items
a.api('DELETE', f'/liveBroadcasts?id={VID}')
print('deleted', VID)
print('remaining upcoming:', [(b['id'], b['snippet']['title']) for b in a.broadcasts('upcoming')])
