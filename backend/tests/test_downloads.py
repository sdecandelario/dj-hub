import unittest

from app.core import downloads as rd, names
from app.core.audio import decoder_problems


def item(name, **extra):
    base = {'path': f'/dl/{name}', 'name': name, 'tag_artist': '', 'tag_title': '', 'album': '', 'year': '',
            'has_art': False, 'bitrate_kbps': 320, 'codec': 'mp3', 'status': 'OK', 'corrupt_frames': 0,
            'duration_seconds': 250.0, 'true_peak_dbtp': -0.5, 'hf_gap_19k_db': 60.0, 'sha256': name,
            'audio_md5': name}
    base.update(extra)
    return base


class Remasters(unittest.TestCase):
    def test_remaster_labels_are_left_out_of_inbox_names_but_other_labels_stay(self):
        from app.core.names import strip_remaster
        self.assertEqual(strip_remaster('Wardance - 2005 Digital Remaster'), 'Wardance')
        self.assertEqual(strip_remaster('Blue Monday (Remastered 2015)'), 'Blue Monday')
        self.assertEqual(strip_remaster('Heroes - 2017 Remaster'), 'Heroes')
        self.assertEqual(strip_remaster('Atmosphere - Extended Mix'), 'Atmosphere - Extended Mix')
        self.assertEqual(strip_remaster('Song (Club Remix)'), 'Song (Club Remix)')
        self.assertEqual(strip_remaster('Remaster'), 'Remaster')

    def test_spelling_slips_are_similar_but_different_songs_are_not(self):
        from app.core.names import is_similar, match_key
        self.assertTrue(is_similar(match_key('Liaisons Dangereuses', 'Los Niños Del Parque'),
                                   match_key('Liason Dangereuse', 'Los Niños en el Parque')))
        self.assertFalse(is_similar(match_key('Killing Joke', 'Wardance'), match_key('Killing Joke', 'Warfare')))
        self.assertFalse(is_similar(match_key('The Cure', 'Lullaby'), match_key('The Cure', 'Lovesong')))
        self.assertFalse(is_similar(match_key('DAF', 'Kebab'), match_key('DAF', 'Kebab')))   # exact matches are not "similar"

    def test_download_with_a_slightly_different_library_spelling_is_flagged(self):
        library = rd.library_index([{'kind': 'genre', 'artist': 'Liason Dangereuse', 'title': 'Los Niños en el Parque',
                                     'path': 'Genres/EBM/x.mp3'}])
        new = item('Liaisons Dangereuses - Los Niños Del Parque.mp3', artist='Liaisons Dangereuses', title='Los Niños Del Parque')
        song = rd.build_songs([new], library)[0]
        self.assertEqual(song['in_library'], ['Genres/EBM/x.mp3'])
        self.assertTrue(song['in_library_similar'])

    def test_same_song_key_ignores_version_labels_but_not_remixes(self):
        from app.core.names import match_key
        self.assertEqual(match_key('Killing Joke', 'Wardance - 2005 Digital Remaster'), match_key('Killing Joke', 'Wardance'))
        self.assertNotEqual(match_key('A', 'Song (Club Remix)'), match_key('A', 'Song'))
        for label in ('(Jane Doe Extended Mix)', '(Curses Edit)', '- Boris Dlugosch Mix'):
            self.assertNotEqual(match_key('A', f'Song {label}'), match_key('A', 'Song'), label)
        for label in ('(Extended Mix)', '(2025 Mix)', '(7" Radio Mix)', '- Original 12" Version', '(Single Edit)'):
            self.assertEqual(match_key('A', f'Song {label}'), match_key('A', 'Song'), label)

    def test_songs_match_when_one_artist_credit_holds_the_other(self):
        from app.core.names import SongIndex
        songs = SongIndex()
        songs.add('Stardust', 'Music (Radio Edit)', 'old')
        self.assertEqual(songs.find('Stardust, Benjamin Diamond', 'Music'), ['old'])
        self.assertEqual(songs.find('Benjamin Diamond & Stardust', 'Music'), ['old'])
        self.assertEqual(songs.find('Benjamin Diamond', 'Music'), [])
        self.assertEqual(songs.find('Stardust', 'Music (Club Remix)'), [])
        self.assertEqual(songs.find('', 'Music'), [])


class Names(unittest.TestCase):
    def test_parse_real_filename_shapes(self):
        cases = {
            '02 Port Isabel (1)': ('', 'Port Isabel'),
            'Led Er Est - Port Isabel': ('Led Er Est', 'Port Isabel'),
            '07 - Boy Harsher - Tears': ('Boy Harsher', 'Tears'),
            'Boy Harsher - Careful - 07 - Tears': ('Boy Harsher', 'Tears'),
            '03-kontravoid_chelsey_crowley-losing_game-e91d69c1': ('kontravoid chelsey crowley', 'losing game'),
            '2-05 Dead Souls': ('', 'Dead Souls'),
            '0888 - Sisters Of Mercy - Temple Of Love': ('Sisters Of Mercy', 'Temple Of Love'),
            '3 Take Me Higher - QUAL': ('Take Me Higher', 'QUAL'),
        }
        for stem, expected in cases.items():
            self.assertEqual(names.parse_download_filename(stem), expected, stem)

    def test_different_mixes_are_not_similar_spellings(self):
        index = names.SongIndex()
        index.add('John Roe', 'A Rather Long Song Title (Jane Doe Extended Mix)', 'mix')
        self.assertEqual(index.similar('John Roe', 'A Rather Long Song Title (Jane Doe Extended Remix)'), [])
        self.assertEqual(index.similar('John Ro', 'A Rather Long Song Title (Jane Doe Extended Mix)'), ['mix'])

    def test_split_version(self):
        self.assertEqual(names.split_version('Marian (Remastered)')[:2], ('Marian', 'Remastered'))
        self.assertEqual(names.split_version('Last In The Club (Album Version)')[:2], ('Last In The Club', 'Album Version'))
        self.assertEqual(names.split_version('Losing Game [ft. Chelsey Crowley]')[0], 'Losing Game')
        self.assertEqual(names.split_version('Losing Game feat. Chelsey Crowley')[0], 'Losing Game')
        base, _, remix = names.split_version('Street Pulse Beat [Boy Harsher Remix]')
        self.assertTrue(remix)
        self.assertIn('Remix', base)

    def test_normalize(self):
        self.assertEqual(names.normalize("Ricky’s Hand"), names.normalize("Ricky's Hand"))
        self.assertEqual(names.normalize('Ricky\x92s Hand'), names.normalize("Ricky's Hand"))
        self.assertEqual(names.normalize('The Sisters of Mercy'), names.normalize('Sisters Of Mercy'))
        self.assertEqual(names.normalize('Durdu Dünya'), names.normalize('Durdu Dunya'))
        self.assertEqual(names.normalize('Rendez-Vous'), names.normalize('Rendez Vous'))


class Grouping(unittest.TestCase):
    def test_tags_and_untagged_files_join(self):
        items = [item('02 Port Isabel.mp3', tag_artist='Led Er Est', tag_title='Port Isabel'),
                 item('Led Er Est - Port Isabel.mp3'),
                 item('02 Port Isabel (1).mp3'),
                 item('05 Marian (Remastered).mp3', tag_artist='The Sisters Of Mercy', tag_title='Marian (Remastered)'),
                 item('05 - Marian (Version).mp3', tag_artist='The Sisters of Mercy', tag_title='Marian (Version)'),
                 item('Special Interest - Street Pulse Beat [Boy Harsher Remix].mp3'),
                 item('Special Interest - Street Pulse Beat.mp3')]
        groups = sorted(sorted(i['name'] for i in g) for g in rd.group_files(items))
        self.assertIn(['02 Port Isabel (1).mp3', '02 Port Isabel.mp3', 'Led Er Est - Port Isabel.mp3'], groups)
        self.assertIn(['05 - Marian (Version).mp3', '05 Marian (Remastered).mp3'], groups)
        self.assertIn(['Special Interest - Street Pulse Beat [Boy Harsher Remix].mp3'], groups)

    def test_same_song_with_different_names_is_grouped(self):
        items = [item('2-DAF-el que.mp3', tag_artist='DAF', tag_title='el que'),
                 item('02 - El que.mp3', tag_artist='Deutsch Amerikanische Freundschaft', tag_title='El Que'),
                 item('02 El Que.mp3', tag_artist='Deutsch Amerikanische Freundschaft', tag_title='El Que'),
                 item('08 the invincible limit - push.mp3', tag_artist='The Invincible Limit', tag_title='Push!'),
                 item('The Invincible limit-Push!.wmv.mp3'),
                 item('Special Interest - Street Pulse Beat [Boy Harsher Remix].mp3'),
                 item('Special Interest - Street Pulse Beat.mp3'),
                 item('Other Band - El Que.mp3')]
        groups = sorted(sorted(i['name'] for i in g) for g in rd.group_files(items))
        self.assertIn(['02 - El que.mp3', '02 El Que.mp3', '2-DAF-el que.mp3'], groups)
        self.assertIn(['08 the invincible limit - push.mp3', 'The Invincible limit-Push!.wmv.mp3'], groups)
        self.assertIn(['Special Interest - Street Pulse Beat [Boy Harsher Remix].mp3'], groups)
        self.assertIn(['Other Band - El Que.mp3'], groups)

    def test_title_tag_that_repeats_the_artist_groups_and_names_without_it(self):
        doubled = item('Los Chunguitos - Me Sabe A Humo (1974) (1).mp3', tag_artist='Los Chunguitos',
                       tag_title='Los Chunguitos - Me Sabe A Humo (1974)')
        items = [doubled, item('036 - Los Chunguitos - Me sabe a humo.mp3')]
        [song] = rd.build_songs(items, rd.library_index([]))
        self.assertEqual(len(song['versions']), 2)
        self.assertEqual(song['song'].lower(), 'los chunguitos - me sabe a humo')
        kept = next(v for v in song['versions'] if v['path'] == doubled['path'])
        self.assertEqual(rd.inbox_name(song, kept), ('Los Chunguitos', 'Me Sabe A Humo (1974)'))

    def test_file_names_turn_a_colon_into_a_dash(self):
        self.assertEqual(names.track_file_name('CERVATANA', 'Cap. IV: La Bomba', '.mp3'), 'CERVATANA - Cap. IV - La Bomba.mp3')
        self.assertEqual(names.track_file_name('Gang of Four', '5:45', '.mp3'), 'Gang of Four - 5-45.mp3')

    def test_artist_prefix_is_only_dropped_when_it_is_the_artist(self):
        self.assertEqual(names.strip_artist_prefix('The Cure', 'the cure - Lullaby'), 'Lullaby')
        self.assertEqual(names.strip_artist_prefix('Boy Harsher', 'Pain - Live'), 'Pain - Live')
        self.assertEqual(names.strip_artist_prefix('', 'A - B'), 'A - B')
        self.assertEqual(names.strip_artist_prefix('Wire', 'Wire'), 'Wire')

    def test_build_songs_marks_other_names(self):
        items = [item('a.mp3', tag_artist='DAF', tag_title='El Que'),
                 item('b.mp3', tag_artist='Deutsch Amerikanische Freundschaft', tag_title='El Que'),
                 item('c.mp3', tag_artist='Deutsch Amerikanische Freundschaft', tag_title='El Que')]
        [song] = rd.build_songs(items, rd.library_index([]))
        self.assertTrue(song['grouped_by_name'])
        self.assertEqual([v['name'] for v in song['versions'] if v['name_differs']], ['a.mp3'])


class Suggestion(unittest.TestCase):
    def test_identical_and_same_audio(self):
        a = item('a.mp3', sha256='x', audio_md5='m')
        b = item('b (1).mp3', sha256='x', audio_md5='m')
        c = item('c.mp3', sha256='y', audio_md5='m')
        rd.annotate_group([a, b, c])
        self.assertEqual(a['identical_to'], ['b (1).mp3'])
        self.assertEqual(a['same_audio_as'], ['c.mp3'])
        self.assertEqual(c['same_audio_as'], ['a.mp3', 'b (1).mp3'])

    def test_order(self):
        transcode = item('fake.mp3', hf_gap_19k_db=100.0, tag_artist='A', tag_title='T', album='X', has_art=True)
        broken = item('broken.mp3', corrupt_frames=3)
        edit = item('edit.mp3', duration_seconds=200.0)
        low = item('low.mp3', bitrate_kbps=192)
        compilation = item('comp.mp3', album='Best of the 80s')
        good = item('good.mp3', album='Album')
        copy = item('good (1).mp3', album='Album')
        items = [transcode, broken, edit, low, compilation, copy, good, item('good2.mp3', album='Album')]
        self.assertEqual(rd.annotate_group(items), good['path'])
        ranked = [i['name'] for i in sorted(items, key=lambda i: i['rank'])]
        self.assertEqual(ranked[-1], 'fake.mp3')
        self.assertLess(ranked.index('comp.mp3'), ranked.index('low.mp3'))
        self.assertLess(ranked.index('low.mp3'), ranked.index('edit.mp3'))
        self.assertLess(ranked.index('edit.mp3'), ranked.index('broken.mp3'))
        self.assertLess(ranked.index('good.mp3'), ranked.index('good (1).mp3'))
        self.assertTrue(transcode['likely_transcode'])
        self.assertTrue(edit['other_edit'])
        self.assertIn('From a compilation', compilation['warnings'])

    def test_much_quieter_version_is_not_suggested(self):
        # Les Savy Fav - Let's Get Out of Here: same master, one copy turned down ~10 LU.
        quiet = item('04 - Lets Get Out of Here.mp3', integrated_lufs=-17.4, true_peak_dbtp=-10.3, hf_gap_19k_db=71.0)
        loud = item('Les Savy Fav - Root for Ruin - 04.mp3', integrated_lufs=-6.9, true_peak_dbtp=0.2, hf_gap_19k_db=73.0)
        self.assertEqual(rd.annotate_group([quiet, loud]), loud['path'])
        self.assertIn('10.5 LU quieter than another version', quiet['warnings'])
        self.assertFalse(any('quieter' in w for w in loud['warnings']))

    def test_loudness_counts_before_small_peak_overs(self):
        clean = item('a.mp3', integrated_lufs=-17.0, true_peak_dbtp=-8.0)
        clipping = item('b.mp3', integrated_lufs=-7.0, true_peak_dbtp=1.5)
        self.assertEqual(rd.annotate_group([clean, clipping]), clipping['path'])

    def test_small_level_differences_and_unmeasured_loudness_do_not_count(self):
        a = item('a.mp3', integrated_lufs=-10.0, album='Album')
        b = item('b.mp3', integrated_lufs=-7.0)
        c = item('c.mp3')
        self.assertEqual(rd.annotate_group([a, b, c]), a['path'])
        self.assertFalse(any('quieter' in w for i in (a, b, c) for w in i['warnings']))

    def test_loudest_reference_ignores_transcodes(self):
        fake = item('fake.mp3', integrated_lufs=-5.0, hf_gap_19k_db=100.0)
        real = item('real.mp3', integrated_lufs=-12.0)
        self.assertEqual(rd.annotate_group([fake, real]), real['path'])
        self.assertFalse(any('quieter' in w for w in real['warnings']))

    def test_only_mp3_is_valid(self):
        mp3 = item('ok.mp3', bitrate_kbps=192)
        flac = item('song.flac', codec='flac', bitrate_kbps=900, hf_gap_19k_db=30.0)
        fake = item('song.mp3', codec='aac')   # .mp3 name, other audio inside
        self.assertEqual(rd.annotate_group([flac, fake, mp3]), mp3['path'])   # a FLAC never wins
        self.assertTrue(flac['invalid'] and fake['invalid'])
        self.assertFalse(mp3['invalid'])
        self.assertIn('Not an MP3 (FLAC)', flac['warnings'][0])
        self.assertIn('audio is aac', fake['warnings'][0])
        self.assertEqual(mp3['rank'], 0)

    def test_no_suggestion_when_no_mp3(self):
        self.assertIsNone(rd.annotate_group([item('a.wav', codec='pcm_s16le'), item('b.m4a', codec='aac')]))


class Analyzer(unittest.TestCase):
    def test_metadata_is_not_a_decoder_problem(self):
        stderr = ('    artist          : Futuro Terror\n    title           : Invalid Love\n'
                  '[mp3float @ 0x1] Header missing\n'
                  '[aist#0:0/mp3 @ 0x2] Error submitting packet to decoder: Invalid data found\n')
        self.assertEqual(decoder_problems(stderr),
                         ['[aist#0:0/mp3 @ 0x2] Error submitting packet to decoder: Invalid data found'])


class LibraryComparison(unittest.TestCase):
    def verdicts(self, versions, library):
        rd.annotate_group(versions)
        rd.compare_with_library(versions, library)
        return {v['name']: (v['vs_library']['verdict'], v['vs_library']['reason']) for v in versions}

    def test_better_worse_same(self):
        flac = item('flac.flac', codec='flac', bitrate_kbps=900, hf_gap_19k_db=40.0)
        low = item('low.mp3', bitrate_kbps=128)
        same = item('same.mp3', sha256='lib', audio_md5='lib')
        lib = item('lib.mp3', sha256='lib', audio_md5='lib')
        result = self.verdicts([flac, low, same], [lib])
        self.assertEqual(result['flac.flac'][0], 'better')
        self.assertIn('Lossless', result['flac.flac'][1])
        self.assertEqual(result['low.mp3'], ('worse', '128 kbps vs 320 kbps in the library'))
        self.assertEqual(result['same.mp3'][0], 'same')

    def test_much_louder_download_is_not_worse_for_a_lower_bitrate(self):
        loud = item('loud.mp3', bitrate_kbps=192, integrated_lufs=-10.8)
        lib = item('lib.mp3', bitrate_kbps=320, integrated_lufs=-18.1)
        result = self.verdicts([loud], [lib])
        self.assertEqual(result['loud.mp3'][0], 'similar')
        self.assertEqual(loud['vs_library']['loudness_diff'], 7.3)

    def test_similar_level_and_low_bitrate_stay_worse(self):
        same_level = item('a.mp3', bitrate_kbps=192, integrated_lufs=-17.0)
        low = item('b.mp3', bitrate_kbps=128, integrated_lufs=-9.0)
        lib = item('lib.mp3', bitrate_kbps=320, integrated_lufs=-18.1)
        result = self.verdicts([same_level, low], [lib])
        self.assertEqual(result['a.mp3'][0], 'worse')
        self.assertEqual(result['b.mp3'][0], 'worse')

    def test_lossless_library_copy_is_not_flagged_as_not_mp3(self):
        download = item('new.mp3')
        lib = item('lib.flac', codec='flac', bitrate_kbps=900)
        self.verdicts([download], [lib])
        self.assertEqual(lib['warnings'], [])

    def test_transcode_in_library_and_best_copy_wins(self):
        download = item('new.mp3')
        fake = item('fake.mp3', hf_gap_19k_db=100.0)
        good = item('good.mp3', bitrate_kbps=256)
        result = self.verdicts([download], [fake, good])
        self.assertEqual(result['new.mp3'][0], 'better')   # 320 vs the best library copy (256)
        self.assertTrue(any(w.startswith('Likely transcode: almost nothing above 19.5 kHz (HF gap') for w in fake['warnings']))
        self.assertEqual(download['vs_library']['library_path'], good['path'])

    def test_other_edit_is_flagged_not_judged(self):
        download = item('extended.mp3', duration_seconds=400.0)
        lib = item('lib.mp3', sha256='l', audio_md5='l')
        result = self.verdicts([download], [lib])
        self.assertEqual(result['extended.mp3'][0], 'similar')
        self.assertTrue(download['vs_library']['length_differs'])
        self.assertEqual(download['warnings'], [])        # its own ranking is untouched


if __name__ == '__main__':
    unittest.main()


def test_files_still_downloading_are_skipped(tmp_path):
    from app.core import downloads as dl
    partial, done = tmp_path / "a.mp3", tmp_path / "b.mp3"
    partial.write_bytes(b"x")
    done.write_bytes(b"x")
    files, skipped = dl.find_files([tmp_path], busy={str(partial.resolve())})
    assert [p.name for _, p in files] == ["b.mp3"] and [p.name for p in skipped] == ["a.mp3"]


def test_running_soulseek_jobs_mark_their_unfinished_files_busy(env, tmp_path):
    from app.db import session_scope
    from app.models import Job
    from app.services import downloads
    files = [{"done": False, "local_path": str(tmp_path / "partial.mp3")},
             {"done": True, "local_path": str(tmp_path / "done.mp3")},
             {"done": False, "local_path": None}]
    with session_scope() as s:
        s.add(Job(type="soulseek_download", status="running", summary={"songs": {"A B": {"found": 3, "files": files}}}))
        s.add(Job(type="soulseek_download", status="interrupted",
                  summary={"songs": {"C D": {"found": 1, "files": [{"done": False, "local_path": str(tmp_path / "old.mp3")}]}}}))
    with session_scope() as s:
        assert downloads.soulseek_busy(s) == {str((tmp_path / "partial.mp3").resolve())}
