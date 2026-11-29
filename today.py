import datetime
import hashlib
import os
import time
from pathlib import Path
from xml.sax.saxutils import escape

import requests
from dateutil import relativedelta

# Fine-grained personal access token with All Repositories access:
# Account permissions: read:Followers, read:Starring, read:Watching
# Repository permissions: read:Commit statuses, read:Contents, read:Metadata
USER_NAME = os.environ.get('USER_NAME', 'Nimmanagotitharunkumarhello')
QUERY_COUNT = {
    'user_getter': 0,
    'follower_getter': 0,
    'graph_repos_stars': 0,
    'recursive_loc': 0,
    'graph_commits': 0,
    'loc_query': 0,
}

THEMES = {
    'dark_mode.svg': {
        'bg': '#161b22',
        'text': '#c9d1d9',
        'key': '#ffa657',
        'value': '#a5d6ff',
        'add': '#3fb950',
        'del': '#f85149',
        'cc': '#616e7f',
    },
    'light_mode.svg': {
        'bg': '#f6f8fa',
        'text': '#24292f',
        'key': '#953800',
        'value': '#0a3069',
        'add': '#1a7f37',
        'del': '#cf222e',
        'cc': '#c2cfde',
    },
}


def get_headers():
    token = os.environ.get('ACCESS_TOKEN')
    if not token:
        raise EnvironmentError('ACCESS_TOKEN environment variable is required to query GitHub GraphQL API.')
    return {'authorization': f'token {token}'}


def format_plural(unit):
    return 's' if unit != 1 else ''


def daily_readme(birthday):
    """Return formatted age string, e.g. 'XX years, XX months, XX days'."""
    diff = relativedelta.relativedelta(datetime.datetime.today(), birthday)
    return '{} {}, {} {}, {} {}{}'.format(
        diff.years, 'year' + format_plural(diff.years),
        diff.months, 'month' + format_plural(diff.months),
        diff.days, 'day' + format_plural(diff.days),
        ' 🎂' if (diff.months == 0 and diff.days == 0) else '',
    )


def get_uptime():
    """Return dynamic uptime from BIRTH_DATE (YYYY-MM-DD) or default academic uptime."""
    birth_env = os.environ.get('BIRTH_DATE', '').strip()
    if birth_env:
        try:
            birthday = datetime.datetime.strptime(birth_env, '%Y-%m-%d')
            return daily_readme(birthday)
        except ValueError:
            pass
    return 'B.E. CSE (2024–2028)'


def query_count(funct_id):
    QUERY_COUNT[funct_id] += 1


def simple_request(func_name, query, variables):
    request = requests.post(
        'https://api.github.com/graphql',
        json={'query': query, 'variables': variables},
        headers=get_headers(),
        timeout=30,
    )
    if request.status_code == 200:
        payload = request.json()
        if 'errors' in payload:
            raise Exception(func_name, 'GraphQL errors:', payload['errors'], QUERY_COUNT)
        return request
    raise Exception(func_name, 'has failed with a', request.status_code, request.text, QUERY_COUNT)


def graph_commits(start_date, end_date):
    query_count('graph_commits')
    query = '''
    query($start_date: DateTime!, $end_date: DateTime!, $login: String!) {
        user(login: $login) {
            contributionsCollection(from: $start_date, to: $end_date) {
                contributionCalendar {
                    totalContributions
                }
            }
        }
    }'''
    variables = {'start_date': start_date, 'end_date': end_date, 'login': USER_NAME}
    request = simple_request(graph_commits.__name__, query, variables)
    return int(request.json()['data']['user']['contributionsCollection']['contributionCalendar']['totalContributions'])


def stars_counter(data):
    return sum(node['node']['stargazerCount'] for node in data)


def graph_repos_stars(count_type, owner_affiliation, cursor=None):
    query_count('graph_repos_stars')
    query = '''
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 100, after: $cursor, ownerAffiliations: $owner_affiliation) {
                totalCount
                edges {
                    node {
                        ... on Repository {
                            nameWithOwner
                            stargazerCount
                        }
                    }
                }
                pageInfo {
                    endCursor
                    hasNextPage
                }
            }
        }
    }'''
    variables = {'owner_affiliation': owner_affiliation, 'login': USER_NAME, 'cursor': cursor}
    request = simple_request(graph_repos_stars.__name__, query, variables)
    repos = request.json()['data']['user']['repositories']
    if count_type == 'repos':
        return repos['totalCount']
    if count_type == 'stars':
        total = stars_counter(repos['edges'])
        if repos['pageInfo']['hasNextPage']:
            total += graph_repos_stars('stars', owner_affiliation, repos['pageInfo']['endCursor'])
        return total
    return 0


def force_close_file(data, cache_comment):
    os.makedirs('cache', exist_ok=True)
    filename = 'cache/' + hashlib.sha256(USER_NAME.encode('utf-8')).hexdigest() + '.txt'
    with open(filename, 'w', encoding='utf-8') as f:
        f.writelines(cache_comment)
        f.writelines(data)
    print('Partial cache saved to', filename)


def recursive_loc(owner, repo_name, owner_id, data, cache_comment, addition_total=0, deletion_total=0, my_commits=0, cursor=None):
    query_count('recursive_loc')
    query = '''
    query ($repo_name: String!, $owner: String!, $cursor: String) {
        repository(name: $repo_name, owner: $owner) {
            defaultBranchRef {
                target {
                    ... on Commit {
                        history(first: 100, after: $cursor) {
                            totalCount
                            edges {
                                node {
                                    ... on Commit {
                                        committedDate
                                    }
                                    author {
                                        user {
                                            id
                                        }
                                    }
                                    deletions
                                    additions
                                }
                            }
                            pageInfo {
                                endCursor
                                hasNextPage
                            }
                        }
                    }
                }
            }
        }
    }'''
    variables = {'repo_name': repo_name, 'owner': owner, 'cursor': cursor}
    request = requests.post(
        'https://api.github.com/graphql',
        json={'query': query, 'variables': variables},
        headers=get_headers(),
        timeout=30,
    )
    if request.status_code == 200:
        branch_ref = request.json()['data']['repository']['defaultBranchRef']
        if branch_ref is not None:
            history = branch_ref['target']['history']
            return loc_counter_one_repo(
                owner, repo_name, owner_id, data, cache_comment, history, addition_total, deletion_total, my_commits
            )
        return 0, 0, 0

    force_close_file(data, cache_comment)
    if request.status_code == 403:
        raise Exception("Too many requests in a short amount of time! Hit GitHub anti-abuse limit.")
    raise Exception('recursive_loc() has failed with a', request.status_code, request.text, QUERY_COUNT)


def loc_counter_one_repo(owner, repo_name, owner_id, data, cache_comment, history, addition_total, deletion_total, my_commits):
    for node in history['edges']:
        if node['node']['author']['user'] == owner_id:
            my_commits += 1
            addition_total += node['node']['additions']
            deletion_total += node['node']['deletions']

    if not history['edges'] or not history['pageInfo']['hasNextPage']:
        return addition_total, deletion_total, my_commits
    return recursive_loc(
        owner, repo_name, owner_id, data, cache_comment,
        addition_total, deletion_total, my_commits, history['pageInfo']['endCursor']
    )


def flush_cache(edges, filename, comment_size):
    data = []
    if os.path.exists(filename) and comment_size > 0:
        with open(filename, 'r', encoding='utf-8') as f:
            data = f.readlines()[:comment_size]
    with open(filename, 'w', encoding='utf-8') as f:
        f.writelines(data)
        for node in edges:
            repo_hash = hashlib.sha256(node['node']['nameWithOwner'].encode('utf-8')).hexdigest()
            f.write(f'{repo_hash} 0 0 0 0\n')


def cache_builder(edges, owner_id, comment_size, force_cache, loc_add=0, loc_del=0):
    os.makedirs('cache', exist_ok=True)
    cached = True
    filename = 'cache/' + hashlib.sha256(USER_NAME.encode('utf-8')).hexdigest() + '.txt'
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            data = f.readlines()
    except FileNotFoundError:
        data = ['This line is a comment block. Write whatever you want here.\n'] * comment_size
        with open(filename, 'w', encoding='utf-8') as f:
            f.writelines(data)

    if len(data) - comment_size != len(edges) or force_cache:
        cached = False
        flush_cache(edges, filename, comment_size)
        with open(filename, 'r', encoding='utf-8') as f:
            data = f.readlines()

    cache_comment = data[:comment_size]
    data = data[comment_size:]
    for index, edge in enumerate(edges):
        repo_hash, commit_count, *_ = data[index].split()
        expected_hash = hashlib.sha256(edge['node']['nameWithOwner'].encode('utf-8')).hexdigest()
        if repo_hash == expected_hash:
            branch_ref = edge['node']['defaultBranchRef']
            if branch_ref is not None:
                remote_commits = branch_ref['target']['history']['totalCount']
                if int(commit_count) != remote_commits:
                    owner, repo_name = edge['node']['nameWithOwner'].split('/')
                    additions, deletions, my_commits = recursive_loc(
                        owner, repo_name, owner_id, data, cache_comment
                    )
                    data[index] = f'{repo_hash} {remote_commits} {my_commits} {additions} {deletions}\n'
            else:
                data[index] = f'{repo_hash} 0 0 0 0\n'

    with open(filename, 'w', encoding='utf-8') as f:
        f.writelines(cache_comment)
        f.writelines(data)

    for line in data:
        parts = line.split()
        loc_add += int(parts[3])
        loc_del += int(parts[4])
    return [loc_add, loc_del, loc_add - loc_del, cached]


def loc_query(owner_affiliation, owner_id, comment_size=0, force_cache=False, cursor=None, edges=None):
    if edges is None:
        edges = []
    query_count('loc_query')
    query = '''
    query ($owner_affiliation: [RepositoryAffiliation], $login: String!, $cursor: String) {
        user(login: $login) {
            repositories(first: 60, after: $cursor, ownerAffiliations: $owner_affiliation) {
                edges {
                    node {
                        ... on Repository {
                            nameWithOwner
                            defaultBranchRef {
                                target {
                                    ... on Commit {
                                        history {
                                            totalCount
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                pageInfo {
                    endCursor
                    hasNextPage
                }
            }
        }
    }'''
    variables = {'owner_affiliation': owner_affiliation, 'login': USER_NAME, 'cursor': cursor}
    request = simple_request(loc_query.__name__, query, variables)
    repos = request.json()['data']['user']['repositories']
    edges.extend(repos['edges'])
    if repos['pageInfo']['hasNextPage']:
        return loc_query(owner_affiliation, owner_id, comment_size, force_cache, repos['pageInfo']['endCursor'], edges)
    return cache_builder(edges, owner_id, comment_size, force_cache)


def commit_counter(comment_size):
    total_commits = 0
    filename = 'cache/' + hashlib.sha256(USER_NAME.encode('utf-8')).hexdigest() + '.txt'
    with open(filename, 'r', encoding='utf-8') as f:
        data = f.readlines()[comment_size:]
    for line in data:
        total_commits += int(line.split()[2])
    return total_commits


def user_getter(username):
    query_count('user_getter')
    query = '''
    query($login: String!) {
        user(login: $login) {
            id
            createdAt
        }
    }'''
    request = simple_request(user_getter.__name__, query, {'login': username})
    user = request.json()['data']['user']
    return {'id': user['id']}, user['createdAt']


def follower_getter(username):
    query_count('follower_getter')
    query = '''
    query($login: String!) {
        user(login: $login) {
            followers {
                totalCount
            }
        }
    }'''
    try:
        request = simple_request(follower_getter.__name__, query, {'login': username})
        return int(request.json()['data']['user']['followers']['totalCount'])
    except Exception:
        rest = requests.get(f'https://api.github.com/users/{username}', timeout=30)
        rest.raise_for_status()
        return int(rest.json()['followers'])


def perf_counter(funct, *args):
    start = time.perf_counter()
    result = funct(*args)
    return result, time.perf_counter() - start


def make_dots(total_width, left_len, right_len):
    """Build dotted-leader padding so left + dots + right aligns cleanly."""
    dots_count = max(2, total_width - left_len - right_len - 2)
    return ' ' + ('.' * dots_count) + ' '


def kv_tspan(y, key_parts, value_text, line_width=62, right_x=475):
    """Render a neofetch key-value line with dotted leader."""
    key_label = '.'.join(key_parts)
    # '. ' + key_label + ':'
    left_len = 2 + len(key_label) + 1
    dots = make_dots(line_width, left_len, len(value_text))
    key_xml = '.'.join(f'<tspan class="key">{escape(k)}</tspan>' for k in key_parts)
    return (
        f'<tspan x="{right_x}" y="{y}" class="cc">. </tspan>'
        f'{key_xml}:<tspan class="cc">{dots}</tspan>'
        f'<tspan class="value">{escape(value_text)}</tspan>'
    )


def render_svg(filename, ascii_lines, uptime, stats):
    """Render dark_mode.svg or light_mode.svg with ASCII art and neofetch stats."""
    palette = THEMES[filename]
    width = 1110
    height = 590
    right_x = 475
    line_width = 62

    ascii_tspans = []
    for i, line in enumerate(ascii_lines[:35]):
        y = 30 + i * 16
        ascii_tspans.append(f'<tspan x="15" y="{y}">{escape(line)}</tspan>')

    repos_str = f"{stats['repos']:,}"
    contrib_str = f"{stats['contributed']:,}"
    stars_str = f"{stats['stars']:,}"
    commits_str = f"{stats['commits']:,}"
    followers_str = f"{stats['followers']:,}"
    loc_net_str = f"{stats['loc_net']:,}"
    loc_add_str = f"{stats['loc_add']:,}"
    loc_del_str = f"{stats['loc_del']:,}"

    # Format GitHub Stats lines to align at the exact same 62-char width
    repos_left = '. Repos: '
    repos_mid = f'{repos_str} {{Contributed: {contrib_str}}} | Stars: '
    repos_dots_1 = '.' * max(2, 16 - len(repos_left) - len(repos_str))
    repos_used = len(repos_left) + len(repos_dots_1) + 2 + len(repos_mid) + len(stars_str)
    repos_dots_2 = '.' * max(2, line_width - repos_used - 2)

    commits_left = '. Commits: '
    commits_mid = f'{commits_str} | Followers: '
    commits_dots_1 = '.' * max(2, 18 - len(commits_left) - len(commits_str))
    commits_used = len(commits_left) + len(commits_dots_1) + 2 + len(commits_mid) + len(followers_str)
    commits_dots_2 = '.' * max(2, line_width - commits_used - 2)

    loc_prefix = '. Lines of Code on GitHub: '
    loc_suffix = f'{loc_net_str} ( {loc_add_str}++, {loc_del_str}-- )'
    loc_dots = '.' * max(1, line_width - len(loc_prefix) - len(loc_suffix) - 2)

    info_lines = [
        f'<tspan x="{right_x}" y="34"><tspan class="key">tharun</tspan>@<tspan class="key">kumar</tspan> {"—" * 49}</tspan>',
        kv_tspan(56, ['OS'], 'Windows 11, Linux, Android', line_width, right_x),
        kv_tspan(78, ['Uptime'], uptime, line_width, right_x),
        kv_tspan(100, ['Host'], 'Sathyabama Institute of Science & Tech', line_width, right_x),
        kv_tspan(122, ['Kernel'], 'AI/ML & Full-Stack Developer', line_width, right_x),
        kv_tspan(144, ['IDE'], 'VS Code, Google Antigravity', line_width, right_x),
        f'<tspan x="{right_x}" y="166" class="cc">. </tspan>',
        kv_tspan(188, ['Languages', 'Programming'], 'Python, Java, JavaScript', line_width, right_x),
        kv_tspan(210, ['Languages', 'Web & AI'], 'React, Tailwind, Firebase, Gemini API', line_width, right_x),
        kv_tspan(232, ['Languages', 'Markup'], 'HTML5, CSS3, LaTeX', line_width, right_x),
        f'<tspan x="{right_x}" y="254" class="cc">. </tspan>',
        f'<tspan x="{right_x}" y="282">- <tspan class="key">Contact</tspan> {"—" * 52}</tspan>',
        kv_tspan(304, ['Email', 'Personal'], 'nimmanagotitarunkumar@gmail.com', line_width, right_x),
        kv_tspan(326, ['GitHub'], 'Nimmanagotitharunkumarhello', line_width, right_x),
        kv_tspan(348, ['Portfolio'], 'working on v4', line_width, right_x),
        kv_tspan(370, ['LinkedIn'], 'nimmanagotitharunkumar', line_width, right_x),
        f'<tspan x="{right_x}" y="392" class="cc">. </tspan>',
        f'<tspan x="{right_x}" y="420">- <tspan class="key">GitHub Stats</tspan> {"—" * 47}</tspan>',
        (
            f'<tspan x="{right_x}" y="446" class="cc">. </tspan>'
            f'<tspan class="key">Repos</tspan>:<tspan class="cc" id="repo_data_dots"> {repos_dots_1} </tspan>'
            f'<tspan class="value" id="repo_data">{repos_str}</tspan> '
            f'{{<tspan class="key">Contributed</tspan>: <tspan class="value" id="contrib_data">{contrib_str}</tspan>}} | '
            f'<tspan class="key">Stars</tspan>:<tspan class="cc" id="star_data_dots"> {repos_dots_2} </tspan>'
            f'<tspan class="value" id="star_data">{stars_str}</tspan>'
        ),
        (
            f'<tspan x="{right_x}" y="468" class="cc">. </tspan>'
            f'<tspan class="key">Commits</tspan>:<tspan class="cc" id="commit_data_dots"> {commits_dots_1} </tspan>'
            f'<tspan class="value" id="commit_data">{commits_str}</tspan> | '
            f'<tspan class="key">Followers</tspan>:<tspan class="cc" id="follower_data_dots"> {commits_dots_2} </tspan>'
            f'<tspan class="value" id="follower_data">{followers_str}</tspan>'
        ),
        (
            f'<tspan x="{right_x}" y="490" class="cc">. </tspan>'
            f'<tspan class="key">Lines of Code on GitHub</tspan>:<tspan class="cc" id="loc_data_dots"> {loc_dots} </tspan>'
            f'<tspan class="value" id="loc_data">{loc_net_str}</tspan> '
            f'( <tspan class="addColor" id="loc_add">{loc_add_str}</tspan><tspan class="addColor">++</tspan>, '
            f'<tspan class="delColor" id="loc_del">{loc_del_str}</tspan><tspan class="delColor">--</tspan> )'
        ),
    ]

    svg_content = f"""<?xml version='1.0' encoding='UTF-8'?>
<svg xmlns="http://www.w3.org/2000/svg" font-family="ConsolasFallback,Consolas,monospace" width="{width}px" height="{height}px" font-size="15px">
<style>
@font-face {{
src: local('Consolas'), local('Consolas Bold');
font-family: 'ConsolasFallback';
font-display: swap;
-webkit-size-adjust: 109%;
size-adjust: 109%;
}}
.key {{fill: {palette['key']};}}
.value {{fill: {palette['value']};}}
.addColor {{fill: {palette['add']};}}
.delColor {{fill: {palette['del']};}}
.cc {{fill: {palette['cc']};}}
text, tspan {{white-space: pre;}}
</style>
<rect width="{width}px" height="{height}px" fill="{palette['bg']}" rx="15"/>
<text x="15" y="30" fill="{palette['text']}" class="ascii" font-size="14px">
{chr(10).join(ascii_tspans)}
</text>
<text x="{right_x}" y="34" fill="{palette['text']}">
{chr(10).join(info_lines)}
</text>
</svg>
"""
    Path(filename).write_text(svg_content, encoding='utf-8')


def load_ascii(path='ascii.txt'):
    return Path(path).read_text(encoding='utf-8').splitlines()


if __name__ == '__main__':
    ascii_lines = load_ascii('ascii.txt')
    uptime = get_uptime()

    user_data, _ = perf_counter(user_getter, USER_NAME)
    owner_id, _ = user_data
    total_loc, _ = perf_counter(loc_query, ['OWNER', 'COLLABORATOR', 'ORGANIZATION_MEMBER'], owner_id, 7)
    commit_data, _ = perf_counter(commit_counter, 7)
    star_data, _ = perf_counter(graph_repos_stars, 'stars', ['OWNER'])
    repo_data, _ = perf_counter(graph_repos_stars, 'repos', ['OWNER'])
    contrib_data, _ = perf_counter(graph_repos_stars, 'repos', ['OWNER', 'COLLABORATOR', 'ORGANIZATION_MEMBER'])
    follower_data, _ = perf_counter(follower_getter, USER_NAME)

    stats = {
        'repos': repo_data,
        'contributed': contrib_data,
        'stars': star_data,
        'commits': commit_data,
        'followers': follower_data,
        'loc_add': total_loc[0],
        'loc_del': total_loc[1],
        'loc_net': total_loc[2],
    }

    for svg_name in ('dark_mode.svg', 'light_mode.svg'):
        render_svg(svg_name, ascii_lines, uptime, stats)

    print('Updated dark_mode.svg and light_mode.svg')
    print('Total GitHub GraphQL API calls:', sum(QUERY_COUNT.values()))
