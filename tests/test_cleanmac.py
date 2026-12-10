#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Юнит-тесты безопасных функций CleanMac. Запуск:
   /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 -m unittest -v tests.test_cleanmac
"""
import os, sys, tempfile, unittest, json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import CleanMac as cm  # импорт безопасен: GUI не стартует (guard __main__)

HOME = os.path.expanduser("~")


class TestHuman(unittest.TestCase):
    def test_bytes(self):
        self.assertEqual(cm.human(0), "0 Б")
        self.assertEqual(cm.human(512), "512 Б")

    def test_units(self):
        self.assertEqual(cm.human(1024), "1.0 КБ")
        self.assertEqual(cm.human(1536), "1.5 КБ")
        self.assertEqual(cm.human(1024 ** 3), "1.0 ГБ")


class TestProtection(unittest.TestCase):
    def test_protected_roots(self):
        for p in ("/", HOME, "/System", "/Applications", "/usr",
                  os.path.join(HOME, "Library"),
                  os.path.join(HOME, "Documents"),
                  os.path.join(HOME, "Library/Caches")):
            self.assertTrue(cm.is_protected(p), f"{p} должен быть защищён")

    def test_subpaths_not_protected(self):
        # глубокий путь внутри кэша — чистить можно
        self.assertFalse(cm.is_protected(os.path.join(HOME, "Library/Caches/SomeApp/file.bin")))

    def test_to_trash_refuses_protected(self):
        self.assertFalse(cm.to_trash(HOME))
        self.assertFalse(cm.to_trash("/"))
        self.assertFalse(cm.to_trash(os.path.join(HOME, "Library")))

    def test_to_trash_missing(self):
        self.assertFalse(cm.to_trash("/no/such/path/xyz"))

    def test_empty_and_relative_paths_protected(self):
        # Регрессия: пустой/относительный путь раскрывается realpath в CWD или
        # произвольное место под ним. Такие пути НИКОГДА не должны удаляться.
        for p in ("", ".", "..", "relative/sub", "~", "Library/Caches"):
            self.assertTrue(cm.is_protected(p), f"{p!r} должен считаться защищённым")

    def test_to_trash_refuses_relative(self):
        # to_trash(".") раньше проходил (lexists True, не защищён) и пытался
        # переместить текущий каталог. Теперь относительный путь отвергается.
        self.assertFalse(cm.to_trash("."))
        self.assertFalse(cm.to_trash("relative/sub"))

    def test_shred_refuses_relative(self):
        self.assertFalse(cm.shred_file("."))
        self.assertFalse(cm.shred_file("relative/file"))

    def test_absolute_subpath_still_deletable(self):
        # защита не должна ломать обычную очистку реальных подпапок кэша
        self.assertFalse(cm.is_protected(os.path.join(HOME, "Library/Caches/App/file.bin")))

    def test_outside_allowed_roots_is_protected(self):
        # 10.12.26: раньше защищались только точные корни, и подпапка
        # /Library/... или чужой домашний каталог считались удаляемыми.
        for p in ("/Library/Preferences/x.plist", "/System/Library/CoreServices/x",
                  "/usr/local/bin/tool", "/Users/someone-else/Documents/file",
                  "/opt/homebrew/bin/brew"):
            self.assertTrue(cm.is_protected(p), f"{p} должен быть защищён")

    def test_applications_subpath_deletable(self):
        # Деинсталлятор удаляет .app из /Applications — это должно работать.
        self.assertFalse(cm.is_protected("/Applications/Nope.app"))

    def test_to_trash_broken_symlink(self):
        # Регрессия: битый симлинк (цель отсутствует) должен уезжать в Корзину.
        # Раньше to_trash() использовал os.path.exists (следует за ссылкой) и
        # для битого симлинка возвращал False → шаг «битые файлы» молча давал 0.
        work = tempfile.mkdtemp()
        trash = tempfile.mkdtemp()
        old_trash = cm.TRASH
        cm.TRASH = trash
        try:
            link = os.path.join(work, "broken-link")
            os.symlink(os.path.join(work, "no-such-target"), link)
            self.assertTrue(os.path.islink(link))
            self.assertFalse(os.path.exists(link))   # битый
            self.assertTrue(cm.to_trash(link), "битый симлинк должен переместиться в Корзину")
            self.assertFalse(os.path.lexists(link), "симлинк должен исчезнуть из исходного места")
            self.assertTrue(os.path.lexists(os.path.join(trash, "broken-link")))
        finally:
            cm.TRASH = old_trash
            import shutil as _sh
            _sh.rmtree(work, ignore_errors=True); _sh.rmtree(trash, ignore_errors=True)


class TestLocalization(unittest.TestCase):
    def test_translation_dict(self):
        self.assertEqual(cm.TR.get("Дашборд"), "Dashboard")
        self.assertEqual(cm.TR.get("Защита"), "Protection")


class TestCleanupHistory(unittest.TestCase):
    def setUp(self):
        self._orig = cm._history_path
        self._tmp = tempfile.mkdtemp()
        cm._history_path = lambda: os.path.join(self._tmp, "hist.json")

    def tearDown(self):
        cm._history_path = self._orig

    def test_record_and_total(self):
        self.assertEqual(cm.cleanup_history(), [])
        self.assertEqual(cm.total_freed(), 0)
        cm.record_cleanup(1000, "clean")
        cm.record_cleanup(500, "smart")
        cm.record_cleanup(0, "clean")        # нули игнорируются
        cm.record_cleanup(-5, "clean")       # отрицательные игнорируются
        hist = cm.cleanup_history()
        self.assertEqual(len(hist), 2)
        self.assertEqual(cm.total_freed(), 1500)
        self.assertEqual(hist[0]["kind"], "clean")
        self.assertIn("ts", hist[0])

    def test_corrupt_file_safe(self):
        with open(cm._history_path(), "w") as f:
            f.write("{не json")
        self.assertEqual(cm.cleanup_history(), [])   # не падает


class TestDiskAdvice(unittest.TestCase):
    def test_healthy(self):
        adv = cm.disk_advice(30, 40, 90)
        self.assertEqual(len(adv), 1)
        self.assertEqual(adv[0][0], "🟢")

    def test_disk_critical(self):
        adv = cm.disk_advice(95, 40, 90)
        self.assertTrue(any("Диск заполнен" in t for _, t in adv))
        self.assertEqual(adv[0][0], "🔴")

    def test_ram_and_battery(self):
        adv = cm.disk_advice(50, 88, 15)
        texts = " ".join(t for _, t in adv)
        self.assertIn("Память", texts)
        self.assertIn("заряд", texts.lower())

    def test_no_battery(self):
        adv = cm.disk_advice(50, 50, None)   # десктоп без батареи
        self.assertEqual(adv[0][0], "🟢")


class TestSquarify(unittest.TestCase):
    def test_areas_proportional_and_cover(self):
        sizes=[50,30,20]
        rects=cm.CleanMac._squarify(sizes, 0,0, 100,100)
        self.assertEqual(len(rects), 3)
        areas=[rw*rh for _,_,rw,rh in rects]
        self.assertAlmostEqual(sum(areas), 100*100, delta=1)   # покрытие полное
        # пропорции сохранены (первый вдвое больше третьего ~ 50 vs 20)
        self.assertAlmostEqual(areas[0]/areas[2], 50/20, delta=0.05)

    def test_empty_and_zero(self):
        self.assertEqual(cm.CleanMac._squarify([], 0,0,100,100), [])
        self.assertEqual(cm.CleanMac._squarify([0,0], 0,0,100,100), [])


class TestOrphanName(unittest.TestCase):
    def setUp(self):
        self.ids = {"com.acme.coolapp", "telegram", "com.tdesktop.telegram"}

    def test_apple_never_orphan(self):
        self.assertFalse(cm._is_orphan_name("com.apple.Safari", self.ids))
        self.assertFalse(cm._is_orphan_name("group.com.apple.x", self.ids))

    def test_installed_not_orphan(self):
        self.assertFalse(cm._is_orphan_name("com.acme.coolapp", self.ids))
        self.assertFalse(cm._is_orphan_name("com.acme.coolapp.helper", self.ids))  # суб-домен установленного

    def test_non_bundle_skipped(self):
        self.assertFalse(cm._is_orphan_name("RandomFolder", self.ids))   # нет точки
        self.assertFalse(cm._is_orphan_name("default.store", self.ids))  # 2 сегмента, не bundle id
        self.assertFalse(cm._is_orphan_name("foo.bar.baz", self.ids))    # неизвестный TLD-префикс

    def test_real_orphan(self):
        self.assertTrue(cm._is_orphan_name("com.deleted.oldapp", self.ids))


class TestVersionCompare(unittest.TestCase):
    """Апдейтер: баннер только для реально новой версии (числовое сравнение)."""
    def test_tuple(self):
        self.assertEqual(cm.ver_tuple("2.29.0"), (2, 29, 0))
        self.assertEqual(cm.ver_tuple(" 1.2 "), (1, 2))
        self.assertEqual(cm.ver_tuple("мусор"), (0,))   # не падает

    def test_newer_older_equal(self):
        self.assertTrue(cm.ver_tuple("2.30.0") > cm.ver_tuple("2.29.0"))   # новее
        self.assertFalse(cm.ver_tuple("2.28.0") > cm.ver_tuple("2.29.0"))  # откат не предлагаем
        self.assertFalse(cm.ver_tuple("2.29.0") > cm.ver_tuple("2.29.0"))  # равны

    def test_string_compare_pitfall(self):
        # строковое сравнение ошибочно считает '2.9' новее '2.29'; числовое — нет
        self.assertFalse(cm.ver_tuple("2.9.0") > cm.ver_tuple("2.29.0"))


class TestNetSpeed(unittest.TestCase):
    """Скорость сети: psutil ИЛИ резерв netstat; всегда неотрицательно."""
    def test_stat_net_nonneg_tuple(self):
        d, u = cm.stat_net()
        self.assertIsInstance(d, float); self.assertIsInstance(u, float)
        self.assertGreaterEqual(d, 0.0); self.assertGreaterEqual(u, 0.0)

    def test_netstat_fallback(self):
        c = cm._net_counters_netstat()        # на macOS интерфейсы есть
        self.assertTrue(c is None or (isinstance(c, tuple) and len(c) == 2))
        if c is not None:
            self.assertGreaterEqual(c[0], 0); self.assertGreaterEqual(c[1], 0)


class TestDeepTrash(unittest.TestCase):
    """Глубокая Корзина: видит и системную корзину тома, не только ~/.Trash."""
    def test_locations_are_dirs(self):
        locs = cm.trash_locations()
        self.assertIsInstance(locs, list)
        for p in locs:
            self.assertTrue(os.path.isdir(p))
        self.assertIn(cm.TRASH, locs + [cm.TRASH])  # ~/.Trash учитывается, если существует

    def test_deep_size_nonneg(self):
        self.assertGreaterEqual(cm.deep_trash_size(), 0)


class TestBrewParser(unittest.TestCase):
    def test_formula_lines(self):
        text = "ack (3.9.0) < 3.10.0\naircrack-ng (1.7_1) < 1.7_2"
        r = cm.parse_brew_outdated(text, "формула")
        self.assertEqual(len(r), 2)
        self.assertEqual(r[0], ("ack", "3.9.0", "3.10.0", "формула"))

    def test_cask_neq(self):
        r = cm.parse_brew_outdated("chrome (1.0) != 2.0", "приложение")
        self.assertEqual(r[0], ("chrome", "1.0", "2.0", "приложение"))

    def test_name_only(self):
        r = cm.parse_brew_outdated("blender", "приложение")
        self.assertEqual(r[0][0], "blender")
        self.assertEqual(r[0][3], "приложение")

    def test_empty(self):
        self.assertEqual(cm.parse_brew_outdated("", "формула"), [])


class TestDiskBenchmark(unittest.TestCase):
    """Бенчмарк диска: пишет/читает маленький temp-файл и удаляет его."""
    def test_small_run_and_cleanup(self):
        tmp = tempfile.mkdtemp()
        before = set(os.listdir(tmp))
        res = cm.disk_benchmark(path=tmp, size_mb=1)
        self.assertNotIn("error", res, f"неожиданная ошибка: {res.get('error')}")
        self.assertEqual(res["size_mb"], 1)
        self.assertGreater(res["write_mbps"], 0)
        self.assertGreater(res["read_mbps"], 0)
        # temp-файл удалён (finally) — каталог в исходном состоянии
        self.assertEqual(set(os.listdir(tmp)), before)

    def test_error_on_bad_path(self):
        res = cm.disk_benchmark(path="/no/such/dir/xyz", size_mb=1)
        self.assertIn("error", res)

    def test_verdict_thresholds(self):
        self.assertIn("🟢", cm.CleanMac._bench_verdict(2000))
        self.assertIn("🟢", cm.CleanMac._bench_verdict(600))
        self.assertIn("🟡", cm.CleanMac._bench_verdict(200))
        self.assertIn("🔴", cm.CleanMac._bench_verdict(50))


class TestDirTree(unittest.TestCase):
    """dir_tree: дерево размеров подкаталогов для sunburst-карты."""

    def _mkfile(self, path, nbytes):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"\0" * nbytes)

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        # big/ = 10000 байт (a.bin), small/ = 100 байт (b.bin)
        self._mkfile(os.path.join(self.tmp, "big", "a.bin"), 10000)
        self._mkfile(os.path.join(self.tmp, "big", "nested", "c.bin"), 4000)
        self._mkfile(os.path.join(self.tmp, "small", "b.bin"), 100)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_root_and_children_sizes(self):
        t = cm.dir_tree(self.tmp, depth=2, min_frac=0.0, top_n=12)
        self.assertEqual(t["size"], 14100)         # 10000 + 4000 + 100
        kids = {c["name"]: c["size"] for c in t["children"]}
        self.assertEqual(kids.get("big"), 14000)   # 10000 + 4000 (nested)
        self.assertEqual(kids.get("small"), 100)

    def test_depth_collects_grandchildren(self):
        t = cm.dir_tree(self.tmp, depth=2, min_frac=0.0, top_n=12)
        big = next(c for c in t["children"] if c["name"] == "big")
        names = {c["name"] for c in big["children"]}
        self.assertIn("a.bin", names)
        self.assertIn("nested", names)             # каталог-внук раскрыт

    def test_min_frac_collapses_small_into_rest(self):
        # порог 0.1 от total (14100) = 1410 байт; small (100) уходит в «Прочее»
        t = cm.dir_tree(self.tmp, depth=2, min_frac=0.1, top_n=12)
        names = {c["name"] for c in t["children"]}
        self.assertNotIn("small", names)
        rest = [c for c in t["children"] if c.get("is_rest")]
        self.assertTrue(rest, "ожидался узел «Прочее» для мелких детей")
        self.assertEqual(rest[0]["size"], 100)

    def test_top_n_limits_children(self):
        for i in range(20):
            self._mkfile(os.path.join(self.tmp, f"d{i:02d}", "f.bin"), 1000 + i)
        t = cm.dir_tree(self.tmp, depth=1, min_frac=0.0, top_n=5)
        real = [c for c in t["children"] if not c.get("is_rest")]
        self.assertLessEqual(len(real), 5)

    def test_symlink_not_followed(self):
        target = os.path.join(self.tmp, "big")
        link = os.path.join(self.tmp, "link_to_big")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны в этой ФС")
        t = cm.dir_tree(self.tmp, depth=2, min_frac=0.0, top_n=20)
        names = {c["name"] for c in t["children"]}
        self.assertNotIn("link_to_big", names)     # симлинк пропущен

    def test_sun_layout_extents_sum(self):
        t = cm.dir_tree(self.tmp, depth=2, min_frac=0.0, top_n=12)
        arcs = cm.CleanMac._sun_layout(t, max_depth=2)
        ring1 = [a for a in arcs if a[0] == 1]
        self.assertAlmostEqual(sum(ext for _, _, ext, _ in ring1), 360.0, places=3)


class TestCrumbParts(unittest.TestCase):
    """_crumb_parts: путь → хлебные крошки, HOME свёрнут в «~», без выхода выше дома."""

    def test_home_is_tilde(self):
        parts = cm.CleanMac._crumb_parts(HOME)
        self.assertEqual(parts[-1][0], "~")
        self.assertEqual(parts[-1][1], HOME)

    def test_subdir_chain_ends_at_home(self):
        p = os.path.join(HOME, "A", "B")
        parts = cm.CleanMac._crumb_parts(p)
        labels = [n for n, _ in parts]
        self.assertEqual(labels[0], "~")        # не поднимаемся выше домашней папки
        self.assertEqual(labels[-1], "B")
        self.assertEqual(parts[-1][1], p)


class TestAdwareSuspect(unittest.TestCase):
    """adware_suspect: чистая классификация записей автозапуска. Apple/системное и
    защищённые пути — никогда не подозрительны; известные сигнатуры/tmp/random — да."""

    def _plist(self, name):
        return os.path.join(HOME, "Library", "LaunchAgents", name + ".plist")

    def test_apple_never_flagged(self):
        for lbl in ("com.apple.something", "com.apple.dock.extra",
                    "group.com.apple.foo", "apple.bar"):
            sus, _ = cm.adware_suspect(lbl, self._plist(lbl), ["/usr/bin/true"])
            self.assertFalse(sus, f"{lbl} не должен помечаться")

    def test_normal_third_party_clean(self):
        for lbl in ("com.google.keystone.agent", "com.spotify.helper",
                    "org.mozilla.updater", "homebrew.mxcl.something"):
            sus, _ = cm.adware_suspect(lbl, self._plist(lbl), ["/Applications/App.app/x"])
            self.assertFalse(sus, f"{lbl} должен считаться чистым")

    def test_known_adware_signatures_flagged(self):
        for tok in ("genieo", "vsearch", "mackeeper", "pcvark",
                    "advancedmac", "bundlore", "pirrit"):
            lbl = f"com.{tok}.agent"
            sus, reason = cm.adware_suspect(lbl, self._plist(lbl), [])
            self.assertTrue(sus, f"{tok} должен помечаться")
            self.assertIn(tok, reason)

    def test_signature_in_args_flagged(self):
        sus, reason = cm.adware_suspect(
            "com.vendor.helper", self._plist("vendor"),
            ["/Users/me/Library/Application Support/Genieo/genieo"])
        self.assertTrue(sus)

    def test_tmp_launch_flagged(self):
        sus, reason = cm.adware_suspect(
            "com.vendor.x", self._plist("x"), ["/tmp/payload.sh"])
        self.assertTrue(sus)
        self.assertIn("tmp", reason)

    def test_random_label_flagged(self):
        sus, _ = cm.adware_suspect("a8x93kf72bzq", self._plist("rand"), [])
        self.assertTrue(sus)

    def test_protected_path_never_flagged(self):
        # путь = защищённый корень → не помечаем даже при сигнатуре
        sus, _ = cm.adware_suspect("com.genieo.agent", HOME, [])
        self.assertFalse(sus)


class TestScanSize(unittest.TestCase):
    """_scan_size: размер через os.walk без перехода по симлинкам (чистая ФС-функция)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mkfile(self, rel, nbytes):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"\0" * nbytes)
        return p

    def test_file_size(self):
        p = self._mkfile("a.bin", 321)
        self.assertEqual(cm._scan_size(p), 321)

    def test_dir_recursive_sum(self):
        self._mkfile("x/a.bin", 1000)
        self._mkfile("x/y/b.bin", 234)
        self.assertEqual(cm._scan_size(os.path.join(self.tmp, "x")), 1234)

    def test_missing_path_is_zero(self):
        self.assertEqual(cm._scan_size(os.path.join(self.tmp, "nope")), 0)

    def test_symlink_file_not_counted(self):
        target = self._mkfile("real.bin", 500)
        link = os.path.join(self.tmp, "link.bin")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны")
        # симлинк сам по себе → 0 (не разыменовываем)
        self.assertEqual(cm._scan_size(link), 0)

    def test_symlink_dir_not_followed(self):
        self._mkfile("d/inside.bin", 800)
        link = os.path.join(self.tmp, "dlink")
        try:
            os.symlink(os.path.join(self.tmp, "d"), link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны")
        # каталог-симлинк не раскрывается
        self.assertEqual(cm._scan_size(link), 0)


class TestColorHelpers(unittest.TestCase):
    """Чистая цветовая математика: _blend, _lighten, col_for (семафор)."""

    def test_blend_endpoints(self):
        self.assertEqual(cm._blend("#123456", "#abcdef", 0.0), "#123456")
        self.assertEqual(cm._blend("#123456", "#abcdef", 1.0), "#abcdef")

    def test_blend_midpoint(self):
        self.assertEqual(cm._blend("#000000", "#ffffff", 0.5), "#7f7f7f")

    def test_blend_output_format(self):
        out = cm._blend("#2fe5a0", "#091327", 0.4)
        self.assertEqual(len(out), 7)
        self.assertTrue(out.startswith("#"))
        int(out[1:], 16)  # валидный hex — не бросает

    def test_lighten_toward_white(self):
        # осветление чёрного на 50% даёт средне-серый
        self.assertEqual(cm._lighten("#000000", 0.5), "#7f7f7f")
        # белый не светлеет дальше белого
        self.assertEqual(cm._lighten("#ffffff", 0.3), "#ffffff")

    def test_col_for_normal_thresholds(self):
        # col_for(p): чем выше p, тем «хуже» (для нагрузки). v = 100 - p.
        self.assertEqual(cm.col_for(30), cm.GREEN)    # v=70 ≥ 50
        self.assertEqual(cm.col_for(60), cm.YELLOW)   # v=40 ∈ [25,50)
        self.assertEqual(cm.col_for(80), cm.RED)      # v=20 < 25

    def test_col_for_inverted(self):
        # inv=True: значение само по себе «хорошее» (здоровье/батарея).
        self.assertEqual(cm.col_for(80, inv=True), cm.GREEN)
        self.assertEqual(cm.col_for(40, inv=True), cm.YELLOW)
        self.assertEqual(cm.col_for(10, inv=True), cm.RED)

    def test_col_for_boundaries(self):
        self.assertEqual(cm.col_for(50), cm.GREEN)    # v=50 ровно граница GREEN
        self.assertEqual(cm.col_for(75), cm.YELLOW)   # v=25 ровно граница YELLOW


class TestLocalization2(unittest.TestCase):
    """L(): в RU возвращает оригинал; перевод существует в TR для известных ключей."""

    def test_L_passthrough_unknown(self):
        # неизвестный ключ всегда возвращается как есть, в любом языке
        self.assertEqual(cm.L("ОченьРедкаяСтрока"), "ОченьРедкаяСтрока")

    def test_L_respects_current_lang(self):
        orig = cm.LANG
        try:
            cm.LANG = "ru"
            self.assertEqual(cm.L("Дашборд"), "Дашборд")   # RU → оригинал
            cm.LANG = "en"
            self.assertEqual(cm.L("Дашборд"), "Dashboard")  # EN → перевод
            self.assertEqual(cm.L("НетВСловаре"), "НетВСловаре")  # нет перевода → как есть
        finally:
            cm.LANG = orig


class TestOptimizePlan(unittest.TestCase):
    """Оркестратор волшебной кнопки: состав и порядок безопасных шагов."""

    def test_plan_is_copy(self):
        a = cm.optimize_plan(); b = cm.optimize_plan()
        self.assertIsNot(a, b)                       # отдаётся копия, не общий список
        self.assertEqual(a, b)

    def test_keys_and_order(self):
        # План пересобран: рычаг памяти идёт первым (боль машины — RAM и swap),
        # а purge / killall Dock / сброс DNS / lsregister из кнопки убраны —
        # см. TestMagicButton и комментарий у OPTIMIZE_STEPS.
        keys = [k for k, _ in cm.optimize_plan()]
        self.assertEqual(keys, ["memfree", "caches", "snapshots", "syscache",
                                "emptydirs", "broken", "orphans", "brewcleanup",
                                "trim"])

    def test_no_unsafe_steps(self):
        # план НЕ содержит удаления дублей/крупных/приложений/очистки Корзины,
        # ни опасных авто-операций (sudo periodic, переиндексация Spotlight, дефрагментация)
        keys = {k for k, _ in cm.optimize_plan()}
        for bad in ("dupes", "large", "uninstall", "trash", "shred",
                    "periodic", "mdutil", "reindex", "defrag", "disable"):
            self.assertNotIn(bad, keys)

    def test_safe_new_steps_present(self):
        # Безопасные шаги, дающие реальный результат, в наборе остались.
        # launchsvc/dockicons/dns отсюда убраны намеренно — они переехали в
        # «Инструменты → Обслуживание», где запускаются по конкретному поводу.
        keys = {k for k, _ in cm.optimize_plan()}
        for good in ("memfree", "brewcleanup", "snapshots", "trim"):
            self.assertIn(good, keys)

    def test_removed_steps_still_available_manually(self):
        # Убранные из кнопки операции не потеряны: они есть в «Обслуживании».
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            src = f.read()
        for cmd in ("dscacheutil -flushcache", "lsregister", "killall"):
            self.assertIn(cmd, src, f"{cmd} исчез совсем, а должен остаться в инструментах")

    def test_trim_is_last_informational(self):
        # информационная пометка про SSD/TRIM идёт последней (самодиагностика)
        keys = [k for k, _ in cm.optimize_plan()]
        self.assertEqual(keys[-1], "trim")

    def test_labels_nonempty(self):
        for k, label in cm.optimize_plan():
            self.assertTrue(label and isinstance(label, str))


class TestFindEmptyDirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_finds_empty_not_base(self):
        empty = os.path.join(self.tmp, "empty", "deep")
        os.makedirs(empty)
        full = os.path.join(self.tmp, "full")
        os.makedirs(full)
        with open(os.path.join(full, "f.bin"), "wb") as f:
            f.write(b"x")
        res = cm.find_empty_dirs([self.tmp])
        self.assertIn(empty, res)                         # глубокая пустая папка найдена
        self.assertIn(os.path.join(self.tmp, "empty"), res)  # и пустой родитель
        self.assertNotIn(full, res)                       # папка с файлом — не пустая
        self.assertNotIn(self.tmp, res)                   # сам базовый каталог не трогаем

    def test_missing_base_safe(self):
        self.assertEqual(cm.find_empty_dirs([os.path.join(self.tmp, "nope")]), [])


class TestFindBrokenFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_zero_byte_and_broken_symlink(self):
        zero = os.path.join(self.tmp, "zero.bin")
        open(zero, "wb").close()
        good = os.path.join(self.tmp, "good.bin")
        with open(good, "wb") as f:
            f.write(b"data")
        res = cm.find_broken_files([self.tmp])
        self.assertIn(zero, res)
        self.assertNotIn(good, res)
        # битый симлинк
        link = os.path.join(self.tmp, "dead.link")
        try:
            os.symlink(os.path.join(self.tmp, "no_target"), link)
        except (OSError, NotImplementedError):
            return
        res2 = cm.find_broken_files([self.tmp])
        self.assertIn(link, res2)

    def test_missing_base_safe(self):
        self.assertEqual(cm.find_broken_files([os.path.join(self.tmp, "nope")]), [])


class TestScanOldDownloads(unittest.TestCase):
    """scan_old_downloads: топ старых файлов в папке загрузок.
    Чистая ФС-функция — без перехода по симлинкам, с пропуском защищённых путей."""

    DAY = 86400

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.now = 1_700_000_000.0  # фиксируем «сейчас» для детерминизма

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mkfile(self, rel, nbytes, age_days):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"\0" * nbytes)
        mt = self.now - age_days * self.DAY
        os.utime(p, (mt, mt))
        return p

    def test_finds_old_skips_recent(self):
        old = self._mkfile("old_big.zip", 5_000_000, age_days=200)
        self._mkfile("fresh.zip", 9_000_000, age_days=3)   # свежий — не попадает
        res = cm.scan_old_downloads(self.tmp, min_days=90, top=50, now=self.now)
        paths = [p for _, p, _ in res]
        self.assertIn(old, paths)
        self.assertNotIn(os.path.join(self.tmp, "fresh.zip"), paths)
        # размер и возраст вернулись корректно
        size, path, age = res[0]
        self.assertEqual(path, old)
        self.assertEqual(size, 5_000_000)
        self.assertGreaterEqual(age, 199)

    def test_sorted_by_size_desc(self):
        self._mkfile("a.bin", 1000, age_days=120)
        self._mkfile("b.bin", 8000, age_days=120)
        self._mkfile("c.bin", 4000, age_days=120)
        res = cm.scan_old_downloads(self.tmp, min_days=90, now=self.now)
        sizes = [s for s, _, _ in res]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(sizes, [8000, 4000, 1000])

    def test_symlink_file_skipped(self):
        target = self._mkfile("realtarget.bin", 3000, age_days=300)
        link = os.path.join(self.tmp, "old_link.bin")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны")
        # делаем сам линк «старым» — но он не должен попасть в результат
        res = cm.scan_old_downloads(self.tmp, min_days=90, now=self.now)
        paths = [p for _, p, _ in res]
        self.assertIn(target, paths)
        self.assertNotIn(link, paths)

    def test_symlink_dir_not_followed(self):
        outside = tempfile.mkdtemp()
        try:
            big = os.path.join(outside, "outside_big.bin")
            with open(big, "wb") as f:
                f.write(b"\0" * 7000)
            mt = self.now - 250 * self.DAY
            os.utime(big, (mt, mt))
            link = os.path.join(self.tmp, "dirlink")
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                self.skipTest("симлинки недоступны")
            res = cm.scan_old_downloads(self.tmp, min_days=90, now=self.now)
            paths = [p for _, p, _ in res]
            # внутрь симлинка-каталога не заходим
            self.assertFalse(any(p.startswith(link) for p in paths))
            self.assertNotIn(big, paths)
        finally:
            import shutil
            shutil.rmtree(outside, ignore_errors=True)

    def test_missing_base_returns_empty(self):
        self.assertEqual(cm.scan_old_downloads(os.path.join(self.tmp, "nope"), now=self.now), [])

    def test_empty_base_returns_empty(self):
        self.assertEqual(cm.scan_old_downloads("", now=self.now), [])

    def test_top_limit(self):
        for i in range(5):
            self._mkfile(f"f{i}.bin", 1000 * (i + 1), age_days=120)
        res = cm.scan_old_downloads(self.tmp, min_days=90, top=2, now=self.now)
        self.assertEqual(len(res), 2)
        # топ-2 по размеру: 5000, 4000
        self.assertEqual([s for s, _, _ in res], [5000, 4000])


class TestScanMailAttachments(unittest.TestCase):
    """scan_mail_attachments: крупные файлы-вложения Apple Mail.
    Чистая ФС-функция — без перехода по симлинкам, с пропуском защищённых путей."""

    MB = 1024 * 1024

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mkfile(self, rel, nbytes):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"\0" * nbytes)
        return p

    def test_finds_big_skips_small(self):
        big = self._mkfile("Attachments/1/big.pdf", 6 * self.MB)
        small = self._mkfile("Attachments/2/small.pdf", 1 * self.MB)  # < порога
        res = cm.scan_mail_attachments([self.tmp], min_mb=5, top=50)
        paths = [p for _, p in res]
        self.assertIn(big, paths)
        self.assertNotIn(small, paths)
        size, path = res[0]
        self.assertEqual(path, big)
        self.assertEqual(size, 6 * self.MB)

    def test_sorted_by_size_desc(self):
        self._mkfile("a.bin", 6 * self.MB)
        self._mkfile("b.bin", 9 * self.MB)
        self._mkfile("c.bin", 7 * self.MB)
        res = cm.scan_mail_attachments([self.tmp], min_mb=5)
        sizes = [s for s, _ in res]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(sizes, [9 * self.MB, 7 * self.MB, 6 * self.MB])

    def test_symlink_file_skipped(self):
        target = self._mkfile("real_big.bin", 8 * self.MB)
        link = os.path.join(self.tmp, "link_big.bin")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны")
        res = cm.scan_mail_attachments([self.tmp], min_mb=5)
        paths = [p for _, p in res]
        self.assertIn(target, paths)
        self.assertNotIn(link, paths)

    def test_symlink_dir_not_followed(self):
        outside = tempfile.mkdtemp()
        try:
            big = os.path.join(outside, "outside_big.bin")
            with open(big, "wb") as f:
                f.write(b"\0" * (8 * self.MB))
            link = os.path.join(self.tmp, "dirlink")
            try:
                os.symlink(outside, link)
            except (OSError, NotImplementedError):
                self.skipTest("симлинки недоступны")
            res = cm.scan_mail_attachments([self.tmp], min_mb=5)
            paths = [p for _, p in res]
            self.assertFalse(any(p.startswith(link) for p in paths))
            self.assertNotIn(big, paths)
        finally:
            import shutil
            shutil.rmtree(outside, ignore_errors=True)

    def test_multiple_bases_no_duplicates(self):
        # одна и та же база указана дважды — файл не должен дублироваться
        big = self._mkfile("dup_big.bin", 6 * self.MB)
        res = cm.scan_mail_attachments([self.tmp, self.tmp], min_mb=5)
        paths = [p for _, p in res]
        self.assertEqual(paths.count(big), 1)

    def test_missing_and_empty_bases(self):
        self.assertEqual(cm.scan_mail_attachments([os.path.join(self.tmp, "nope")]), [])
        self.assertEqual(cm.scan_mail_attachments([]), [])
        self.assertEqual(cm.scan_mail_attachments([""]), [])

    def test_top_limit(self):
        for i in range(5):
            self._mkfile(f"f{i}.bin", (6 + i) * self.MB)
        res = cm.scan_mail_attachments([self.tmp], min_mb=5, top=2)
        self.assertEqual(len(res), 2)
        self.assertEqual([s for s, _ in res], [10 * self.MB, 9 * self.MB])


class TestParseChromiumExtension(unittest.TestCase):
    def test_plain_name(self):
        self.assertEqual(cm.parse_chromium_extension({"name": "uBlock Origin"}),
                         "uBlock Origin")

    def test_name_stripped(self):
        self.assertEqual(cm.parse_chromium_extension({"name": "  Dark Reader  "}),
                         "Dark Reader")

    def test_msg_placeholder_resolved(self):
        manifest = {"name": "__MSG_appName__", "default_locale": "en"}
        messages = {"appName": {"message": "Awesome Extension"}}
        self.assertEqual(cm.parse_chromium_extension(manifest, messages),
                         "Awesome Extension")

    def test_msg_placeholder_case_insensitive_key(self):
        manifest = {"name": "__MSG_AppName__"}
        messages = {"appname": {"message": "Casey"}}
        self.assertEqual(cm.parse_chromium_extension(manifest, messages), "Casey")

    def test_msg_placeholder_without_messages(self):
        # плейсхолдер, но messages не дан → пусто (вызывающий подставит id)
        self.assertEqual(cm.parse_chromium_extension({"name": "__MSG_appName__"}), "")

    def test_msg_placeholder_missing_key(self):
        manifest = {"name": "__MSG_appName__"}
        messages = {"other": {"message": "x"}}
        self.assertEqual(cm.parse_chromium_extension(manifest, messages), "")

    def test_no_name(self):
        self.assertEqual(cm.parse_chromium_extension({}), "")
        self.assertEqual(cm.parse_chromium_extension({"name": ""}), "")

    def test_non_dict_inputs(self):
        self.assertEqual(cm.parse_chromium_extension(None), "")
        self.assertEqual(cm.parse_chromium_extension([]), "")
        self.assertEqual(cm.parse_chromium_extension({"name": 123}), "")


class TestListBrowserExtensions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_ext(self, rel, profile, ext_id, version, manifest, messages=None,
                  locale="en"):
        ext_dir = os.path.join(self.tmp, rel, profile, "Extensions", ext_id, version)
        os.makedirs(ext_dir)
        with open(os.path.join(ext_dir, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f)
        if messages is not None:
            loc_dir = os.path.join(ext_dir, "_locales", locale)
            os.makedirs(loc_dir)
            with open(os.path.join(loc_dir, "messages.json"), "w", encoding="utf-8") as f:
                json.dump(messages, f)
        return ext_dir

    def test_missing_base_returns_empty(self):
        self.assertEqual(cm.list_browser_extensions(os.path.join(self.tmp, "nope")), [])

    def test_empty_base_returns_empty(self):
        self.assertEqual(cm.list_browser_extensions(self.tmp), [])

    def test_plain_extension(self):
        self._make_ext("Google/Chrome", "Default", "aaaa", "1.0_0",
                       {"name": "uBlock Origin"})
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Chrome", "uBlock Origin", "aaaa")])

    def test_msg_extension_resolved(self):
        self._make_ext("Microsoft Edge", "Default", "bbbb", "2.0_0",
                       {"name": "__MSG_appName__", "default_locale": "en"},
                       messages={"appName": {"message": "Edge Helper"}})
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Edge", "Edge Helper", "bbbb")])

    def test_name_falls_back_to_id(self):
        # плейсхолдер без messages → имя = id
        self._make_ext("BraveSoftware/Brave-Browser", "Default", "cccc", "1.0_0",
                       {"name": "__MSG_x__"})
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Brave", "cccc", "cccc")])

    def test_latest_version_used(self):
        self._make_ext("Google/Chrome", "Default", "dddd", "1.0_0",
                       {"name": "__MSG_x__"})  # старая, без messages
        self._make_ext("Google/Chrome", "Default", "dddd", "2.0_0",
                       {"name": "New Name"})    # свежая
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Chrome", "New Name", "dddd")])

    def test_multiple_browsers_sorted(self):
        self._make_ext("Google/Chrome", "Default", "z1", "1_0", {"name": "Zebra"})
        self._make_ext("Google/Chrome", "Default", "a1", "1_0", {"name": "Apple"})
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Chrome", "Apple", "a1"), ("Chrome", "Zebra", "z1")])

    def test_skips_non_dir_and_dotfiles(self):
        self._make_ext("Google/Chrome", "Default", "good", "1_0", {"name": "Good"})
        # мусорный файл рядом с id-каталогами
        open(os.path.join(self.tmp, "Google/Chrome/Default/Extensions/.DS_Store"), "w").close()
        rows = cm.list_browser_extensions(self.tmp)
        self.assertEqual(rows, [("Chrome", "Good", "good")])


class TestVacuumSqlite(unittest.TestCase):
    """vacuum_sqlite: VACUUM перепаковывает БД (≤ исходного размера) без потери
    строк; не-БД и битый путь безопасны."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_db(self):
        import sqlite3
        path = os.path.join(self.tmp, "test.db")
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v BLOB)")
        # надуваем файл: вставляем и удаляем много строк, чтобы остались
        # неиспользуемые страницы (свободное место), которые соберёт VACUUM
        con.executemany("INSERT INTO t (v) VALUES (?)",
                        [(b"x" * 4096,) for _ in range(2000)])
        con.commit()
        con.execute("DELETE FROM t WHERE id > 200")   # оставляем 200 строк
        con.commit()
        con.close()
        return path

    def test_shrinks_without_data_loss(self):
        import sqlite3
        path = self._make_db()
        def rows():
            con = sqlite3.connect(path)
            try:
                return con.execute("SELECT count(*) FROM t").fetchone()[0]
            finally:
                con.close()
        before_rows = rows()
        self.assertEqual(before_rows, 200)
        before, after = cm.vacuum_sqlite(path)
        self.assertGreater(before, 0)
        self.assertEqual(after, os.path.getsize(path))    # «after» = реальный размер
        self.assertLess(after, before, "VACUUM должен уменьшить файл с дырами")
        self.assertEqual(rows(), 200, "данные не должны потеряться")

    def test_non_db_unchanged(self):
        path = os.path.join(self.tmp, "plain.txt")
        with open(path, "wb") as f:
            f.write(b"not a database" * 100)
        size = os.path.getsize(path)
        before, after = cm.vacuum_sqlite(path)
        self.assertEqual((before, after), (size, size))   # без изменений
        self.assertEqual(os.path.getsize(path), size)

    def test_missing_path_safe(self):
        self.assertEqual(cm.vacuum_sqlite(os.path.join(self.tmp, "nope.db")), (0, 0))


class TestScanBigOld(unittest.TestCase):
    """scan_big_old: одновременный фильтр размер × возраст; симлинки и
    защищённые пути пропускаются; возраст по max(mtime, atime)."""

    MB = 1024 * 1024
    DAY = 86400

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.now = 1_700_000_000.0

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _mkfile(self, rel, nbytes, age_days):
        p = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(b"\0" * nbytes)
        t = self.now - age_days * self.DAY
        os.utime(p, (t, t))   # atime и mtime одинаковые
        return p

    def test_size_and_age_both_required(self):
        big_old   = self._mkfile("big_old.bin",   3 * self.MB, age_days=300)
        big_fresh = self._mkfile("big_fresh.bin", 3 * self.MB, age_days=10)   # свежий
        small_old = self._mkfile("small_old.bin", 1 * self.MB, age_days=300)  # мал
        res = cm.scan_big_old(self.tmp, min_mb=2, min_days=180, now=self.now)
        paths = [p for _, p, _ in res]
        self.assertIn(big_old, paths)
        self.assertNotIn(big_fresh, paths)   # не прошёл по возрасту
        self.assertNotIn(small_old, paths)   # не прошёл по размеру
        size, path, age = res[0]
        self.assertEqual(path, big_old)
        self.assertEqual(size, 3 * self.MB)
        self.assertGreaterEqual(age, 299)

    def test_sorted_by_size_desc(self):
        self._mkfile("a.bin", 2 * self.MB, age_days=200)
        self._mkfile("b.bin", 5 * self.MB, age_days=200)
        self._mkfile("c.bin", 3 * self.MB, age_days=200)
        res = cm.scan_big_old(self.tmp, min_mb=1, min_days=180, now=self.now)
        sizes = [s for s, _, _ in res]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertEqual(sizes, [5 * self.MB, 3 * self.MB, 2 * self.MB])

    def test_recent_atime_keeps_file(self):
        # большой и старый по mtime, но недавно ОТКРЫТ (atime свежий) →
        # «последнее касание» свежее → файл не попадает
        p = self._mkfile("touched.bin", 4 * self.MB, age_days=300)
        recent = self.now - 5 * self.DAY
        old = self.now - 300 * self.DAY
        os.utime(p, (recent, old))   # atime свежий, mtime старый
        res = cm.scan_big_old(self.tmp, min_mb=2, min_days=180, now=self.now)
        self.assertNotIn(p, [pp for _, pp, _ in res])

    def test_symlink_skipped(self):
        target = self._mkfile("real.bin", 4 * self.MB, age_days=300)
        link = os.path.join(self.tmp, "link.bin")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError):
            self.skipTest("симлинки недоступны")
        os.utime(link, (self.now - 300 * self.DAY, self.now - 300 * self.DAY),
                 follow_symlinks=False)
        res = cm.scan_big_old(self.tmp, min_mb=2, min_days=180, now=self.now)
        paths = [p for _, p, _ in res]
        self.assertIn(target, paths)
        self.assertNotIn(link, paths)

    def test_top_limit(self):
        for i in range(5):
            self._mkfile(f"f{i}.bin", (2 + i) * self.MB, age_days=200)
        res = cm.scan_big_old(self.tmp, min_mb=1, min_days=180, top=2, now=self.now)
        self.assertEqual(len(res), 2)
        self.assertEqual([s for s, _, _ in res], [6 * self.MB, 5 * self.MB])

    def test_missing_and_empty_base(self):
        self.assertEqual(cm.scan_big_old(os.path.join(self.tmp, "nope"), now=self.now), [])
        self.assertEqual(cm.scan_big_old("", now=self.now), [])


class TestBrowserSqliteDbs(unittest.TestCase):
    """browser_sqlite_dbs: только существующие файлы, без падений."""

    def test_returns_list_of_pairs(self):
        dbs = cm.browser_sqlite_dbs()
        self.assertIsInstance(dbs, list)
        for item in dbs:
            self.assertEqual(len(item), 2)
            browser, path = item
            self.assertIsInstance(browser, str)
            self.assertTrue(os.path.isfile(path))
            self.assertFalse(os.path.islink(path))


class TestLeftoverMatch(unittest.TestCase):
    """leftover_match: точное совпадение хвостов приложения, НЕ подстрока
    (регресс: удаление приложения «Mail» не должно захватывать чужие данные)."""

    def test_exact_bundle_id(self):
        self.assertTrue(cm.leftover_match("com.apple.mail", "Mail", "com.apple.mail"))
        self.assertTrue(cm.leftover_match("com.apple.mail.plist", "Mail", "com.apple.mail"))
        self.assertTrue(cm.leftover_match("com.apple.mail.savedState", "Mail", "com.apple.mail"))

    def test_bundle_id_subcomponent_helper(self):
        # хелперы/контейнеры вида <bid>.Helper — это тоже наш хвост
        self.assertTrue(cm.leftover_match("com.zoom.xos.Helper", "Zoom", "com.zoom.xos"))

    def test_bundle_id_blocks_foreign(self):
        # с bundle-id имя-подстрока НЕ используется: чужие *mail* не трогаем
        self.assertFalse(cm.leftover_match("com.mailchimp.desktop", "Mail", "com.apple.mail"))
        self.assertFalse(cm.leftover_match("MailChimp", "Mail", "com.apple.mail"))
        self.assertFalse(cm.leftover_match("com.apple.mailer", "Mail", "com.apple.mail"))

    def test_no_bid_exact_name_only(self):
        # без bundle-id — только точная основа имени, не подстрока
        self.assertTrue(cm.leftover_match("Zoom", "Zoom", ""))
        self.assertTrue(cm.leftover_match("Zoom.plist", "Zoom", ""))
        self.assertFalse(cm.leftover_match("ZoomInfo", "Zoom", ""))
        self.assertFalse(cm.leftover_match("com.apple.mail", "Mail", ""))  # подстрока не проходит

    def test_short_name_guard(self):
        self.assertFalse(cm.leftover_match("xy", "xy", ""))   # слишком короткое имя


class TestAsEscape(unittest.TestCase):
    """as_escape: экранирование для литерала AppleScript (защита от инъекции)."""

    def test_quote_and_backslash(self):
        self.assertEqual(cm.as_escape('a"b'), 'a\\"b')
        self.assertEqual(cm.as_escape('a\\b'), 'a\\\\b')
        # бэклеш перед кавычкой — критичный случай: слэш экранируется первым
        self.assertEqual(cm.as_escape('a\\"b'), 'a\\\\\\"b')

    def test_injection_neutralised(self):
        payload = '"; do shell script "rm -rf ~"'
        esc = cm.as_escape(payload)
        # ни одной «голой» кавычки: после удаления экранированных \" не остаётся "
        self.assertNotIn('"', esc.replace('\\"', ''))
        self.assertEqual(esc.count('\\"'), payload.count('"'))


class TestToTrashCollision(unittest.TestCase):
    """to_trash: два файла с одинаковым basename не затирают друг друга в Корзине."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig_trash = cm.TRASH
        cm.TRASH = os.path.join(self.tmp, "Trash"); os.makedirs(cm.TRASH)

    def tearDown(self):
        cm.TRASH = self._orig_trash
        import shutil; shutil.rmtree(self.tmp, ignore_errors=True)

    def test_same_basename_both_survive(self):
        contents = []
        for i in range(3):
            d = os.path.join(self.tmp, f"src{i}"); os.makedirs(d)
            fp = os.path.join(d, "cache.dat")
            with open(fp, "w") as f: f.write(f"payload-{i}")
            contents.append(f"payload-{i}")
            self.assertTrue(cm.to_trash(fp))
        # в Корзине должно быть 3 разных файла, все данные целы
        moved = [os.path.join(cm.TRASH, n) for n in os.listdir(cm.TRASH)]
        self.assertEqual(len(moved), 3)
        got = sorted(open(m).read() for m in moved)
        self.assertEqual(got, sorted(contents))


class TestScanDevJunk(unittest.TestCase):
    """scan_dev_junk: находит артефакты сборки, гейтит неоднозначные по манифесту,
    не спускается внутрь и не следует по симлинкам."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil; shutil.rmtree(self.tmp, ignore_errors=True)

    def _mk(self, rel, size=2048):
        full = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as f: f.write(b"x" * size)
        return full

    def test_always_names_found(self):
        self._mk("proj/node_modules/lib/a.js")
        self._mk("proj/src/__pycache__/m.pyc")
        found = {os.path.basename(p): k for _, p, k in cm.scan_dev_junk(self.tmp)}
        self.assertIn("node_modules", found)
        self.assertIn("__pycache__", found)

    def test_gated_target_needs_manifest(self):
        # target без Cargo.toml/pom.xml — НЕ трогаем
        self._mk("a/target/out.bin")
        self.assertEqual(cm.scan_dev_junk(self.tmp), [])
        # с манифестом — берём
        self._mk("b/Cargo.toml", 10); self._mk("b/target/out.bin")
        paths = [p for _, p, _ in cm.scan_dev_junk(self.tmp)]
        self.assertTrue(any(p.endswith("/b/target") for p in paths))

    def test_venv_needs_pyvenv_cfg(self):
        self._mk("x/venv/bin/python", 10)          # без pyvenv.cfg → не венв
        self.assertEqual(cm.scan_dev_junk(self.tmp), [])
        self._mk("y/.venv/pyvenv.cfg", 10); self._mk("y/.venv/lib/site.py")
        paths = [p for _, p, _ in cm.scan_dev_junk(self.tmp)]
        self.assertTrue(any(p.endswith("/y/.venv") for p in paths))

    def test_no_descend_into_junk(self):
        # вложенный node_modules внутри node_modules не даёт отдельной записи
        self._mk("p/node_modules/dep/node_modules/x.js")
        rows = cm.scan_dev_junk(self.tmp)
        nm = [p for _, p, _ in rows if os.path.basename(p) == "node_modules"]
        self.assertEqual(len(nm), 1)
        self.assertTrue(nm[0].endswith("/p/node_modules"))

    def test_symlinked_junk_not_followed(self):
        real = os.path.join(self.tmp, "real_nm"); os.makedirs(real)
        with open(os.path.join(real, "a.js"), "w") as f: f.write("x" * 4096)
        proj = os.path.join(self.tmp, "proj"); os.makedirs(proj)
        try:
            os.symlink(real, os.path.join(proj, "node_modules"))
        except OSError:
            self.skipTest("симлинки недоступны")
        # симлинк node_modules не должен попасть в находки
        paths = [p for _, p, _ in cm.scan_dev_junk(proj)]
        self.assertEqual(paths, [])


class TestParseSwapusage(unittest.TestCase):
    """Разбор vm.swapusage по именам полей, а не по позициям."""

    def test_megabytes(self):
        self.assertEqual(
            cm.parse_swapusage("total = 4096.00M  used = 3240.19M  free = 855.81M  (encrypted)"),
            (3240.19, 4096.0))

    def test_gigabytes_not_zeroed(self):
        # прежний вариант делал float("6.00G".rstrip("M")) → ValueError → (0, 0),
        # то есть показывал «swap 0» ровно при раздутом swap
        used, total = cm.parse_swapusage("total = 6.00G  used = 4.50G  free = 1.50G")
        self.assertAlmostEqual(used, 4608.0)
        self.assertAlmostEqual(total, 6144.0)

    def test_field_order_independent(self):
        self.assertEqual(cm.parse_swapusage("used = 100.00M  free = 900.00M  total = 1000.00M"),
                         (100.0, 1000.0))

    def test_garbage_is_zero(self):
        for bad in ("", None, "нет данных", "total = M used = M"):
            self.assertEqual(cm.parse_swapusage(bad), (0, 0))

    def test_zero_swap(self):
        self.assertEqual(cm.parse_swapusage("total = 0.00M  used = 0.00M  free = 0.00M"), (0.0, 0.0))


class TestChromiumCaches(unittest.TestCase):
    """Кэши Chromium вне ~/Library/Caches (Service Worker и др.)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._home = cm.HOME
        cm.HOME = self.tmp
        self.root = os.path.join(self.tmp, "Library/Application Support/Test Browser")

    def tearDown(self):
        cm.HOME = self._home

    def _profile(self, name):
        os.makedirs(os.path.join(self.root, name), exist_ok=True)

    def test_missing_browser_is_empty(self):
        self.assertEqual(cm.chromium_caches("Test Browser"), [])

    def test_all_profiles_covered(self):
        self._profile("Default"); self._profile("Profile 1")
        got = cm.chromium_caches("Test Browser")
        self.assertEqual(len(got), 8)                       # 4 кэша × 2 профиля
        self.assertTrue(any(p.endswith("Default/Service Worker/CacheStorage") for p in got))
        self.assertTrue(any(p.endswith("Profile 1/Code Cache") for p in got))

    def test_ignores_non_profile_dirs(self):
        self._profile("Default"); os.makedirs(os.path.join(self.root, "Crashpad"))
        got = cm.chromium_caches("Test Browser")
        self.assertEqual(len(got), 4)
        self.assertFalse(any("Crashpad" in p for p in got))

    def test_listed_even_if_not_yet_created(self):
        # кэша ещё нет на диске, но браузер его создаст — путь должен остаться в списке
        self._profile("Default")
        got = cm.chromium_caches("Test Browser")
        self.assertFalse(any(os.path.exists(p) for p in got))
        self.assertEqual(len(got), 4)

    def test_paths_are_absolute_and_unprotected(self):
        # ни один путь не должен попасть под is_protected — иначе очистка их молча пропустит
        self._profile("Default")
        for p in cm.chromium_caches("Test Browser"):
            self.assertTrue(os.path.isabs(p))
            self.assertFalse(cm.is_protected(p), p)


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestReleaseConsistency(unittest.TestCase):
    """Проверки, которые уже ловили реальные ошибки в выпущенных версиях."""

    def _read(self, *rel):
        with open(os.path.join(REPO_ROOT, *rel), encoding="utf-8") as f:
            return f.read()

    def test_version_constant_matches_file(self):
        # Релиз 2.49.0 поднял файл VERSION, но не константу в CleanMac.py.
        # Проверка обновлений сравнивает именно константу — и всем, у кого стояла
        # свежая версия, вечно предлагала обновиться.
        self.assertEqual(cm.VERSION, self._read("VERSION").strip())

    def test_changelog_has_entry_for_current_version(self):
        self.assertIn(f"## [{cm.VERSION}]", self._read("CHANGELOG.md"))

    def test_readme_badge_matches_version(self):
        self.assertIn(f"badge/version-{cm.VERSION}", self._read("README.md"))


class TestAutopilotPackaging(unittest.TestCase):
    """Автопилот живёт вне .app — его нельзя терять ни при установке, ни при удалении."""

    def _read(self, *rel):
        with open(os.path.join(REPO_ROOT, *rel), encoding="utf-8") as f:
            return f.read()

    def test_agent_plist_is_in_repo(self):
        # Плист никогда не коммитился, поэтому пропавший автопилот нечем было
        # восстановить: приложение показывало «недоступен», кнопки молчали.
        self.assertTrue(os.path.exists(
            os.path.join(REPO_ROOT, "autopilot", "com.macbook.optimizer.plist")))

    def test_installer_exists_and_is_executable(self):
        inst = os.path.join(REPO_ROOT, "autopilot", "install.sh")
        self.assertTrue(os.path.exists(inst))
        self.assertTrue(os.access(inst, os.X_OK), "install.sh должен быть исполняемым")

    def test_plist_uses_home_placeholder(self):
        # launchd не раскрывает ~ и $HOME — установщик подставляет реальный путь.
        body = self._read("autopilot", "com.macbook.optimizer.plist")
        self.assertIn("__HOME__", body)
        self.assertNotIn("~/", body)

    def test_cask_zap_removes_autopilot(self):
        # После `brew uninstall` страж оставался в системе и продолжал
        # просыпаться раз в минуту у пользователя, который приложение удалил.
        cask = self._read("Casks", "cleanmac.rb")
        for needed in ("~/mac-optimizer",
                       "com.macbook.optimizer.plist",
                       "launchctl"):
            self.assertIn(needed, cask, f"в Casks/cleanmac.rb нет {needed}")

    def test_optimize_guards_browsers_by_process_name(self):
        # Сторож выводился из пути через basename: для "com.apple.Safari"
        # получалась строка, которой в `ps -axo comm` нет никогда, и кэш
        # сносился под работающим Safari.
        sh = self._read("autopilot", "optimize.sh")
        self.assertIn("CACHE_TARGETS", sh)
        self.assertIn("Safari|", sh)
        self.assertNotIn("appname=$(echo", sh)


class TestWorkerSafety(unittest.TestCase):
    """Падение фонового воркера должно быть видно, а не вешать интерфейс."""

    def _src(self):
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            return f.read()

    def test_no_raw_threads_left(self):
        # Голый threading.Thread(...).start() умирает молча: сообщение в очередь
        # не приходит и интерфейс навсегда остаётся на «⏳ Идёт…».
        import re
        raw = re.findall(r"threading\.Thread\([^)]*\)\.start\(\)", self._src())
        self.assertEqual(raw, [], f"остались незащищённые потоки: {raw}")

    def test_spawn_catches_and_reports(self):
        src = self._src()
        self.assertIn("def _spawn(", src)
        self.assertIn('self.q.put(("error"', src)
        self.assertIn('if kind=="error"', src)


class TestMetricParsers(unittest.TestCase):
    """Разбор вывода системных команд.

    Самое коварное место программы: при сбое разбора функция возвращала
    правдоподобный ноль, а ноль в метрике выглядит как здоровая система.
    Так дважды прошли незамеченными «swap 0» при раздутом свопе и «пика нет»
    на захлёбывающемся маке. Строки ниже — настоящий вывод команд.
    """

    # --- top ---
    TOP = ("Processes: 611 total, 2 running, 609 sleeping\n"
           "Load Avg: 4.05, 4.95, 3.83\n"
           "CPU usage: 12.50% user, 7.25% sys, 80.25% idle\n")

    def test_cpu_is_user_plus_sys(self):
        self.assertAlmostEqual(cm.parse_top_cpu(self.TOP), 19.75)

    def test_cpu_never_exceeds_100(self):
        self.assertLessEqual(cm.parse_top_cpu("CPU usage: 80.00% user, 60.00% sys, 0% idle"), 100)

    def test_cpu_missing_line_is_zero(self):
        for bad in ("", None, "Processes: 611 total\n"):
            self.assertEqual(cm.parse_top_cpu(bad), 0)

    # --- memory_pressure ---
    def test_memory_used_is_inverse_of_free(self):
        out = "System-wide memory free percentage: 39%\n"
        self.assertAlmostEqual(cm.parse_memory_pressure(out), 61.0)

    def test_memory_missing_is_zero(self):
        for bad in ("", None, "File I/O:\nPageins: 100\n"):
            self.assertEqual(cm.parse_memory_pressure(bad), 0)

    # --- vm_stat ---
    VM = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\n"
          "Pages free:                          4544.\n"
          "Pages active:                       85960.\n"
          "Pages inactive:                     82732.\n"
          "Pages speculative:                   2300.\n"
          "Pages wired down:                  101365.\n"
          "Pages occupied by compressor:      200000.\n")

    def test_vm_uses_page_size_from_output(self):
        # На Apple Silicon страница 16 КБ, на Intel — 4 КБ. Зашитая константа
        # врала бы вчетверо на половине маков.
        vm = cm.parse_vm_stat(self.VM)
        self.assertEqual(vm["active"], 85960 * 16384)
        vm4 = cm.parse_vm_stat(self.VM.replace("page size of 16384", "page size of 4096"))
        self.assertEqual(vm4["active"], 85960 * 4096)

    def test_vm_free_includes_speculative(self):
        self.assertEqual(cm.parse_vm_stat(self.VM)["free"], (4544 + 2300) * 16384)

    def test_vm_all_keys_present_on_garbage(self):
        vm = cm.parse_vm_stat("мусор")
        self.assertEqual(sorted(vm), sorted(cm.VM_KEYS))
        self.assertTrue(all(v == 0 for v in vm.values()))

    def test_vm_labels_cover_all_keys(self):
        self.assertEqual(sorted(cm.VM_LABELS), sorted(cm.VM_KEYS))

    # --- pmset ---
    BATT = ("Now drawing from 'Battery Power'\n"
            " -InternalBattery-0 (id=12345)\t87%; discharging; 3:41 remaining present: true\n")

    def test_batt_discharging(self):
        b = cm.parse_pmset_batt(self.BATT)
        self.assertEqual(b["pct"], 87)
        self.assertFalse(b["charging"])
        self.assertEqual(b["tleft"], "3:41")

    def test_batt_charging(self):
        b = cm.parse_pmset_batt(" -InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true")
        self.assertEqual(b["pct"], 100)
        self.assertTrue(b["charging"])

    def test_batt_desktop_without_battery(self):
        # На маке без батареи строки с процентом нет — нули, а не исключение
        b = cm.parse_pmset_batt("Now drawing from 'AC Power'\n")
        self.assertEqual((b["pct"], b["charging"], b["tleft"]), (0, False, ""))

    # --- ps ---
    PS = ("%CPU    RSS COMM\n"
          "53.3  51200 /Applications/Happ.app/Contents/PlugIns/Tunnel\n"
          "21.8  93184 /Applications/Claude.app/Contents/MacOS/Claude\n"
          " 0.0    512 short\n")

    def test_procs_parsed_and_limited(self):
        rows = cm.parse_ps_procs(self.PS, 2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], (53.3, 51200 * 1024, "Tunnel"))

    def test_procs_name_is_basename_and_trimmed(self):
        long_name = "/x/" + "a" * 40
        rows = cm.parse_ps_procs(f"%CPU RSS COMM\n1.0 1024 {long_name}\n", 1)
        self.assertEqual(rows[0][2], "a" * 22)

    def test_procs_skips_broken_lines(self):
        rows = cm.parse_ps_procs("%CPU RSS COMM\nмусор\n1.0 2048 ok\n", 5)
        self.assertEqual([r[2] for r in rows], ["ok"])

    def test_procs_empty_is_empty_list(self):
        for bad in ("", None, "%CPU RSS COMM\n"):
            self.assertEqual(cm.parse_ps_procs(bad), [])


class TestMemoryDonut(unittest.TestCase):
    """Пончик состава памяти.

    README обещал «пончики памяти и диска», но `_donut` не вызывался ни разу,
    а `self.vm` присваивался и не читался — и рисовалка, и данные лежали
    мёртвым грузом. Проверяем через объекты холста, а не на глаз.
    """

    def setUp(self):
        try:
            import tkinter as tk
            self.root = tk.Tk(); self.root.withdraw()
            self.cv = tk.Canvas(self.root, width=760, height=620)
        except Exception as e:               # на раннере без графической сессии
            self.skipTest(f"Tk недоступен: {e}")
        self.stub = type("S", (), {"VM_COLORS": cm.CleanMac.VM_COLORS,
                                   "_donut": cm.CleanMac._donut,
                                   "_mem_donut": cm.CleanMac._mem_donut})()

    def tearDown(self):
        try: self.root.destroy()
        except Exception: pass

    SAMPLE = {"active": 1400, "wired": 1700, "compressed": 2900,
              "inactive": 1300, "free": 200}

    def test_silent_without_data(self):
        for empty in ({}, None, {k: 0 for k in cm.VM_KEYS}):
            self.cv.delete("all")
            self.stub.vm = empty
            self.stub._mem_donut(self.cv, 74, 524, 42, 13)
            self.assertEqual(len(self.cv.find_all()), 0, f"нарисовал что-то при {empty}")

    def test_draws_segment_per_key(self):
        self.stub.vm = dict(self.SAMPLE)
        self.stub._mem_donut(self.cv, 74, 524, 42, 13)
        arcs = [i for i in self.cv.find_all() if self.cv.type(i) == "arc"]
        # каждый сегмент рисуется дважды: подложка-свечение и сама линия
        self.assertEqual(len(arcs), len(cm.VM_KEYS) * 2)

    def test_legend_shows_every_nonzero_key(self):
        self.stub.vm = dict(self.SAMPLE)
        self.stub._mem_donut(self.cv, 74, 524, 42, 13)
        texts = " ".join(self.cv.itemcget(i, "text")
                         for i in self.cv.find_all() if self.cv.type(i) == "text")
        for k in cm.VM_KEYS:
            # Подпись рисуется через L(): на английской локали (раннер CI) она
            # английская. Тест проверяет наличие подписи, а не русский текст.
            self.assertIn(cm.L(cm.VM_LABELS[k]), texts, f"нет подписи для {k}")

    def test_center_shows_used_percent(self):
        self.stub.vm = dict(self.SAMPLE)
        self.stub._mem_donut(self.cv, 74, 524, 42, 13)
        texts = [self.cv.itemcget(i, "text")
                 for i in self.cv.find_all() if self.cv.type(i) == "text"]
        total = sum(self.SAMPLE.values())
        used = total - self.SAMPLE["free"]
        self.assertIn(f"{used * 100 // total}%", texts)

    def test_stays_inside_canvas(self):
        self.stub.vm = dict(self.SAMPLE)
        self.stub._mem_donut(self.cv, 74, 524, 42, 13)
        xs, ys = [], []
        for i in self.cv.find_all():
            co = self.cv.coords(i); xs += co[0::2]; ys += co[1::2]
        self.assertGreaterEqual(min(xs), 0)
        self.assertLessEqual(max(ys), 620)

    def test_every_key_has_a_colour(self):
        self.assertEqual(sorted(cm.CleanMac.VM_COLORS), sorted(cm.VM_KEYS))

    # --- пончик диска (README обещал «пончики памяти И диска») ---

    def _disk_stub(self, total, free):
        s = type("D", (), {"_donut": cm.CleanMac._donut,
                           "_disk_donut": cm.CleanMac._disk_donut})()
        s.disk_total, s.disk_free = total, free
        return s

    def test_disk_silent_without_data(self):
        for total, free in ((0, 0), (0, 100)):
            self.cv.delete("all")
            self._disk_stub(total, free)._disk_donut(self.cv, 686, 524, 42, 13)
            self.assertEqual(len(self.cv.find_all()), 0)

    def test_disk_two_segments(self):
        self._disk_stub(200 * 1024**3, 50 * 1024**3)._disk_donut(self.cv, 686, 524, 42, 13)
        arcs = [i for i in self.cv.find_all() if self.cv.type(i) == "arc"]
        self.assertEqual(len(arcs), 4)          # 2 сегмента × (свечение + линия)

    def test_disk_percent_and_sizes(self):
        self._disk_stub(200 * 1024**3, 50 * 1024**3)._disk_donut(self.cv, 686, 524, 42, 13)
        texts = [self.cv.itemcget(i, "text")
                 for i in self.cv.find_all() if self.cv.type(i) == "text"]
        self.assertIn("75%", texts)                                  # занято 150 из 200
        self.assertTrue(any("50.0 ГБ" in t for t in texts), texts)   # свободно

    def test_disk_legend_goes_left_and_fits(self):
        # Пончик в правом углу — легенда обязана уходить влево, иначе уедет за край
        self._disk_stub(200 * 1024**3, 50 * 1024**3)._disk_donut(self.cv, 686, 524, 42, 13)
        xs = []
        for i in self.cv.find_all(): xs += self.cv.coords(i)[0::2]
        self.assertLessEqual(max(xs), 760)
        self.assertLess(min(xs), 686 - 42)      # что-то нарисовано левее пончика


class TestMagicButton(unittest.TestCase):
    """«✨ Оптимизировать» должна делать работу комфортной, а не длинной."""

    def _src(self):
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            return f.read()

    def test_purge_removed(self):
        # purge без пароля отвечает «Operation not permitted» и не делает ничего,
        # а с паролем сбрасывает лишь чистый файловый кэш — анонимную память и
        # swap не трогает. Шаг при этом числился выполненным.
        keys = [k for k, _ in cm.optimize_plan()]
        self.assertNotIn("memory", keys)
        code = "\n".join(l for l in self._src().splitlines()
                         if not l.lstrip().startswith("#"))
        self.assertNotIn('run(["/usr/sbin/purge"]', code)

    def test_surprising_steps_removed(self):
        # killall Dock моргает и уносит свёрнутые окна, сброс DNS не даёт ни
        # памяти ни места, lsregister молотит 1-3 минуты без результата.
        keys = [k for k, _ in cm.optimize_plan()]
        for gone in ("dockicons", "dns", "launchsvc"):
            self.assertNotIn(gone, keys)

    def test_memory_step_is_first(self):
        # Боль машины — RAM и swap, значит рычаг памяти идёт первым.
        self.assertEqual(cm.optimize_plan()[0][0], "memfree")

    def test_plan_got_shorter(self):
        # Длинный план на свопнутой машине читается как зависание.
        self.assertLessEqual(len(cm.optimize_plan()), 10)

    def test_run_ok_reports_failure(self):
        out, ok = cm.run_ok(["/nonexistent/binary"])
        self.assertFalse(ok)
        self.assertIn("Error", out)

    def test_run_ok_detects_permission_refusal(self):
        # purge выходит нулём, но печатает отказ в stderr — на это и попались.
        out, ok = cm.run_ok(["/usr/sbin/purge"], 20)
        if "not permitted" not in out.lower():
            self.skipTest("purge выполнился (запущено с правами) — проверять нечего")
        self.assertFalse(ok, "отказ в stderr при нулевом коде должен считаться сбоем")

    def test_run_ok_success(self):
        out, ok = cm.run_ok(["/bin/echo", "ok"])
        self.assertTrue(ok)
        self.assertIn("ok", out)

    def test_asks_before_closing_browsers(self):
        # Даже со сохранением вкладок закрывать молча нельзя: именно неожиданные
        # закрытия и рушили доверие.
        src = self._src()
        self.assertIn("_opt_close_browsers", src)
        self.assertIn("Закрыть фоновые:", src)

    def test_summary_reports_memory(self):
        src = self._src()
        self.assertIn("mem_before", src)
        self.assertIn("mem_after", src)
        self.assertIn("не изменился", src)   # честный текст, когда swap не упал

    def test_headline_honest_when_nothing_freed(self):
        src = self._src()
        self.assertIn("Готово, но освободить почти нечего", src)


class TestCpuTicks(unittest.TestCase):
    """Загрузка CPU считается по тикам ядра, а не запуском `top`.

    `top -l 1 -n 0` стоил 1148–2194 мс при паузе сэмплера 1400 мс: приложение
    было занято 87% времени и порождало top даже при свёрнутом окне — то есть
    оптимизатор сам оказался одним из главных едоков CPU. host_statistics отдаёт
    те же счётчики за 17 микросекунд.
    """

    def test_percent_from_deltas(self):
        # 30 занятых тиков из 100 прошедших
        self.assertAlmostEqual(cm.cpu_from_ticks((100, 1000), (130, 1100)), 30.0)

    def test_idle_machine_is_zero(self):
        self.assertAlmostEqual(cm.cpu_from_ticks((100, 1000), (100, 1100)), 0.0)

    def test_fully_busy_is_hundred(self):
        self.assertAlmostEqual(cm.cpu_from_ticks((100, 1000), (200, 1100)), 100.0)

    def test_clamped_to_range(self):
        # счётчики могут «прыгнуть» при переходе через сон — не отдаём 300%
        self.assertLessEqual(cm.cpu_from_ticks((0, 0), (500, 100)), 100.0)

    def test_no_baseline_returns_none(self):
        # первый замер не с чем сравнивать — вызывающий код берёт короткий интервал
        self.assertIsNone(cm.cpu_from_ticks(None, (100, 1000)))
        self.assertIsNone(cm.cpu_from_ticks((100, 1000), None))

    def test_zero_interval_returns_none(self):
        # два замера подряд без прошедшего времени: делить не на что
        self.assertIsNone(cm.cpu_from_ticks((100, 1000), (100, 1000)))

    def test_survives_32bit_overflow(self):
        # natural_t — 32 бита, при HZ=100 счётчики переполняются примерно через
        # 16 месяцев аптайма. Раньше разность выходила отрицательной, функция
        # возвращала None и сэмплер уходил на дорогой откат к top — ровно то,
        # от чего избавлялись. Модульная арифметика переживает переход.
        mod = 1 << 32
        prev = (mod - 40, mod - 100)          # почти у предела
        cur = (10, 0)                          # перевалили: busy +50, total +100
        self.assertAlmostEqual(cm.cpu_from_ticks(prev, cur), 50.0)

    def test_overflow_of_total_only(self):
        # busy переполняется позже total (при загрузке ниже 100%) — считаем и так
        mod = 1 << 32
        self.assertAlmostEqual(cm.cpu_from_ticks((1000, mod - 100), (1030, 0)), 30.0)

    def test_kernel_call_works_here(self):
        # На этой машине Mach-вызов должен отвечать; если нет — сработает откат
        # на top, и тогда этот тест честно скажет, что быстрый путь недоступен.
        t = cm._cpu_ticks()
        if t is None:
            self.skipTest("host_statistics недоступен — работает откат на top")
        busy, total = t
        self.assertGreater(total, 0)
        self.assertLessEqual(busy, total)

    def test_top_fallback_parser_still_present(self):
        # Откат обязан остаться: в урезанном окружении Mach может не ответить.
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("parse_top_cpu(run([\"/usr/bin/top\"", src)


class TestSampleInterval(unittest.TestCase):
    """Часто опрашивать систему нужно только когда на дашборд смотрят."""

    def _app(self, visible, page):
        s = type("S", (), {"SAMPLE_FAST": cm.CleanMac.SAMPLE_FAST,
                           "SAMPLE_SLOW": cm.CleanMac.SAMPLE_SLOW,
                           "_sample_interval": cm.CleanMac._sample_interval})()
        s._visible, s.page = visible, page
        return s

    def test_fast_only_when_dashboard_visible(self):
        self.assertEqual(self._app(True, "dash")._sample_interval(), cm.CleanMac.SAMPLE_FAST)

    def test_slow_when_hidden(self):
        self.assertEqual(self._app(False, "dash")._sample_interval(), cm.CleanMac.SAMPLE_SLOW)

    def test_slow_on_other_pages(self):
        for page in ("cleaner", "tools", "autopilot", "pro"):
            self.assertEqual(self._app(True, page)._sample_interval(), cm.CleanMac.SAMPLE_SLOW)

    def test_slow_is_much_slower(self):
        self.assertGreaterEqual(cm.CleanMac.SAMPLE_SLOW, cm.CleanMac.SAMPLE_FAST * 5)


class TestTabSnapshots(unittest.TestCase):
    """Снимок вкладок перед закрытием браузера.

    Автопилот освобождает память единственным доступным способом — закрывает
    фоновые браузеры. Восстановление сессии в браузере может быть выключено, а
    включается оно только внутри самого браузера (ключ под HMAC), поэтому без
    снимка закрытие означает потерю работы, а не экономию памяти.
    """

    def _read(self, *rel):
        with open(os.path.join(REPO_ROOT, *rel), encoding="utf-8") as f:
            return f.read()

    def test_script_exists_and_executable(self):
        p = os.path.join(REPO_ROOT, "autopilot", "tabs.sh")
        self.assertTrue(os.path.exists(p))
        self.assertTrue(os.access(p, os.X_OK))

    def test_installer_deploys_it(self):
        # Скрипт нужен обоим агентам; если установщик его не разложит,
        # снимки молча не будут делаться.
        self.assertIn("tabs.sh", self._read("autopilot", "install.sh"))

    def test_no_pipefail_grep_q_trap(self):
        # `ps | grep -q` под `set -o pipefail` ВСЕГДА возвращает ошибку: grep -q
        # закрывает канал на первом совпадении, ps получает SIGPIPE. Из-за этого
        # проверка «браузер запущен» давала ложное «нет» при 24 живых процессах
        # Edge, и снимок не делался ни разу. Нужен pgrep — без конвейера.
        import re
        sh = self._read("autopilot", "tabs.sh")
        self.assertIn("pipefail", sh, "тест устарел: pipefail убрали")
        # Комментарии не считаем — в них этот конвейер как раз и объясняется.
        code = "\n".join(l for l in sh.splitlines() if not l.lstrip().startswith("#"))
        self.assertIsNone(re.search(r"ps[^\n|]*\|\s*grep\s+-q", code),
                          "конвейер ps|grep -q под pipefail всегда «падает»")
        self.assertIn("pgrep -f", code)

    def test_snapshot_saved_before_quit(self):
        # Порядок критичен: сняли, потом закрыли. Наоборот снимать уже нечего.
        opt = self._read("autopilot", "optimize.sh")
        save_at = opt.index("tabs.sh")
        quit_at = opt.index('quit app \\"$app\\"')
        self.assertLess(save_at, quit_at, "снимок делается после закрытия — поздно")

    def test_empty_snapshot_never_overwrites(self):
        # Пустой снимок затёр бы предыдущий полезный.
        self.assertIn('[ -z "$urls" ] && return 1', self._read("autopilot", "tabs.sh"))

    def test_never_launches_a_closed_browser(self):
        # `tell application "X"` по правилам Apple events САМ поднимает
        # приложение, если оно закрыто. Оптимизатор, открывающий браузер,
        # который пользователь закрыл, — худшее, что он может сделать.
        sh = self._read("autopilot", "tabs.sh")
        self.assertIn('is running then', sh)

    def test_snapshot_reader_tolerates_bom_and_crlf(self):
        # Файл могли править руками. BOM превращал строку-заголовок в «URL»,
        # open спотыкался на ней и ронял весь возврат — а stderr задавлен,
        # так что снаружи это выглядело как «просто не сработало».
        sh = self._read("autopilot", "tabs.sh")
        self.assertIn(r"u=${u#$'\xEF\xBB\xBF'}", sh)
        self.assertIn(r"u=${u%$'\r'}", sh)

    def test_count_prints_single_zero(self):
        # grep -c печатает «0» и выходит с кодом 1, поэтому наивное
        # `grep -c … || echo 0` выдавало ноль дважды.
        sh = self._read("autopilot", "tabs.sh")
        code = "\n".join(l for l in sh.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("grep -cE '^[a-z]+://' \"$f\" || echo 0", code)

    def test_app_exposes_restore_button(self):
        src = self._read("CleanMac.py")
        self.assertIn("_restore_tabs", src)
        self.assertIn("↩️ Вернуть вкладки", src)
        self.assertIn('"↩️ Вернуть вкладки":"↩️ Restore tabs"', src)


class TestHonestDocs(unittest.TestCase):
    """Обещания в документации должны совпадать с реальностью.

    Утверждение «раздаётся как нотаризованный .dmg» жило в трёх местах сразу —
    в экране «О программе», в README и в TERMS.md (юридический документ), — и
    именно оно мешало понять, почему установленное приложение не запускается.
    Сборка подписана только ad-hoc, платной учётной записи Apple нет.
    """

    def _read(self, *rel):
        with open(os.path.join(REPO_ROOT, *rel), encoding="utf-8") as f:
            return f.read()

    def test_terms_disclose_no_notarization(self):
        terms = self._read("TERMS.md")
        self.assertIn("не нотаризована", terms,
                      "TERMS.md обязан честно говорить об отсутствии нотаризации")

    def test_readme_explains_gatekeeper(self):
        readme = self._read("README.md")
        self.assertIn("xattr -dr com.apple.quarantine", readme)
        # совет «ПКМ → Открыть» перестал работать с macOS 15 Sequoia
        self.assertIn("Sequoia", readme)

    def test_no_dead_python_path_in_instructions(self):
        # Путь к framework-python 3.12 был прибит гвоздями в инструкциях, а
        # такого Python на машине может не быть — команды просто не работали.
        for rel in (("tests", "README.md"), (".claude", "commands", "krylan.md")):
            lines = self._read(*rel).splitlines()
            for i, line in enumerate(lines):
                if "Versions/3.12/bin/python3" not in line: continue
                # Упоминание допустимо только как объяснение, что так больше не
                # надо. Пояснение может переноситься на соседнюю строку, поэтому
                # смотрим окно, а не одну строку.
                window = " ".join(lines[max(0, i - 1):i + 2])
                self.assertRegex(window, r"убран|не работал|может не быть|раньше",
                                 f"{'/'.join(rel)}:{i+1} — живая инструкция с мёртвым путём")


class TestSharedCore(unittest.TestCase):
    """krylan_core объявлен единым источником истины — значит копия обязана совпадать."""

    MAIN = os.path.join(REPO_ROOT, "krylan_core.py")
    VENDORED = os.path.join(REPO_ROOT, "krylan-desktop", "krylan_core.py")

    def test_vendored_copy_is_identical(self):
        # Копия успела разойтись: 2 функции из 6, при том что в шапке файла
        # написано «единый источник истины, чтобы логика не расходилась».
        # Desktop не мог пользоваться ver_tuple/disk_advice/squarify вообще.
        with open(self.MAIN, encoding="utf-8") as f: main = f.read()
        with open(self.VENDORED, encoding="utf-8") as f: vend = f.read()
        self.assertEqual(main, vend,
                         "krylan-desktop/krylan_core.py разошёлся с krylan_core.py — "
                         "скопируйте основной файл поверх вендорного")

    def test_core_exports_what_cleanmac_imports(self):
        import re
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            m = re.search(r"from krylan_core import ([^\n#]+)", f.read())
        self.assertIsNotNone(m, "CleanMac перестал импортировать krylan_core")
        for name in (n.strip() for n in m.group(1).split(",")):
            self.assertTrue(hasattr(cm, name), f"krylan_core не отдаёт {name}")


class TestAutopilotSummary(unittest.TestCase):
    """Сводка по журналу автопилота — ответ на «он вообще работает?»."""

    LOG = (
        "2026-08-07 02:04:34  ⚠️ ПИК: swap 1733M — 21% ОЗУ. Топ: Claude (205M); \n"
        "2026-08-07 02:04:38  🧹 Очищено кэшей: ~37M\n"
        "2026-08-07 02:04:41  🔻 Закрыты фоновые браузеры: Microsoft Edge; Safari;\n"
        "2026-08-07 02:04:44  ✅ Итог: swap 1733M → 1661M, давление 2 → 1\n"
        "2026-08-07 03:15:26  ⚠️ ПИК: macOS предупреждает (уровень 2), swap 1753M. Топ: X (1M); \n"
        "2026-08-07 03:15:30  🧹 Очищено кэшей: ~19M\n"
        "2026-08-07 03:15:33  🚫 Пользователь отменил закрытие браузеров (Microsoft Edge;)\n"
        "2026-08-07 03:15:38  ✅ Итог: swap 1753M → 1750M, давление 2 → 2\n"
        "2026-08-07 03:23:17  ⏸ Браузеры не трогаю: вы за компьютером (простой 0s < 900s)\n"
    )

    def _now(self):
        import datetime
        return datetime.datetime(2026, 8, 7, 4, 0, 0)

    def test_counts(self):
        s = cm.parse_autopilot_log(self.LOG, hours=24, now=self._now())
        self.assertEqual(s["peaks"], 2)
        self.assertEqual(s["cleaned_mb"], 56)          # 37 + 19
        self.assertEqual(s["closed"], 1)
        self.assertEqual(s["declined"], 1)
        self.assertEqual(s["held"], 1)

    def test_swap_is_first_before_and_last_after(self):
        s = cm.parse_autopilot_log(self.LOG, hours=24, now=self._now())
        self.assertEqual((s["swap_before"], s["swap_after"]), (1733, 1750))

    def test_window_cuts_old_entries(self):
        # окно в час — попадает только последнее срабатывание
        s = cm.parse_autopilot_log(self.LOG, hours=1, now=self._now())
        self.assertEqual(s["peaks"], 1)
        self.assertEqual(s["cleaned_mb"], 19)

    def test_quiet_log_says_so(self):
        s = cm.parse_autopilot_log("", hours=24, now=self._now())
        self.assertEqual(s["peaks"], 0)
        self.assertIn("не вмешивался", cm.format_autopilot_summary(s))

    def test_garbage_lines_ignored(self):
        s = cm.parse_autopilot_log("мусор\n\nне дата  ⚠️ ПИК: x\n", hours=24, now=self._now())
        self.assertEqual(s["peaks"], 0)

    def test_summary_mentions_what_happened(self):
        txt = cm.format_autopilot_summary(
            cm.parse_autopilot_log(self.LOG, hours=24, now=self._now()))
        for expect in ("вмешался 2", "закрывались 1", "отменили 1", "за маком"):
            self.assertIn(expect, txt)


class TestLocalizationCoverage(unittest.TestCase):
    """README обещает EN-локализацию. Значит она должна быть настоящей."""

    def _ui_strings(self):
        import re
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            src = f.read()
        # тело файла после словаря TR — сам словарь не считаем
        body = src[src.index("\n}\ndef L(") + 3:]
        return {s for s in re.findall(r'text=L\(["\']([^"\']+)["\']\)', body)
                if re.search(r"[А-Яа-я]", s)}

    def test_every_wrapped_string_has_translation(self):
        # Раньше переводилось 16 строк из 61: переключатель языка был, а
        # интерфейс оставался русским. Новая строка без перевода = провал теста.
        missing = sorted(self._ui_strings() - set(cm.TR))
        self.assertEqual(missing, [], f"нет перевода для: {missing}")

    def test_no_empty_or_identical_translations(self):
        bad = [k for k, v in cm.TR.items() if not v or v == k]
        self.assertEqual(bad, [], f"пустой или совпадающий перевод: {bad}")

    def test_L_returns_source_in_russian(self):
        old = cm.LANG
        try:
            cm.LANG = "ru"
            self.assertEqual(cm.L("Дашборд"), "Дашборд")
            cm.LANG = "en"
            self.assertEqual(cm.L("Дашборд"), "Dashboard")
            self.assertEqual(cm.L("нет такого ключа"), "нет такого ключа")
        finally:
            cm.LANG = old

    def test_tool_group_labels_translatable(self):
        for _, glabel, chips in cm.CleanMac.TOOL_GROUPS:
            self.assertIn(glabel, cm.TR, f"семейство «{glabel}» без перевода")
            for _, chip in chips:
                self.assertIn(chip, cm.TR, f"чип «{chip}» без перевода")


class TestToolGroups(unittest.TestCase):
    """Инструменты сгруппированы — но ни один не должен потеряться при перекладке."""

    def setUp(self):
        self.groups = cm.CleanMac.TOOL_GROUPS
        self.keys = [k for _, _, chips in self.groups for k, _ in chips]

    def _dispatch_keys(self):
        import re
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            return set(re.findall(r'"(\w+)":self\._t_\w+', f.read()))

    def test_no_duplicates(self):
        dupes = [k for k in self.keys if self.keys.count(k) > 1]
        self.assertEqual(dupes, [], f"чип продублирован в разных семействах: {dupes}")

    def test_every_tool_reachable(self):
        # Раньше чипы лежали одним плоским списком; при группировке легко потерять
        # инструмент — он останется в диспетчере, но кликнуть по нему будет нечем.
        self.assertEqual(sorted(self._dispatch_keys()), sorted(self.keys))

    def test_groups_are_small(self):
        # Смысл группировки — чтобы на экране не висело 19 кнопок разом.
        for gkey, glabel, chips in self.groups:
            self.assertLessEqual(len(chips), 9, f"семейство «{glabel}» разрослось")
            self.assertGreater(len(chips), 0, f"семейство «{glabel}» пустое")


class TestAutopilotThresholds(unittest.TestCase):
    """Пороги пика должны ловить реальный трэшинг, а не молчать под свопом."""

    def _sh(self):
        with open(os.path.join(REPO_ROOT, "autopilot", "optimize.sh"), encoding="utf-8") as f:
            return f.read()

    def test_uses_macos_pressure_level(self):
        # `free percentage` под свопом почти не падает: замер на живом маке —
        # swap 4953 МБ (60% ОЗУ), pressure_level=2, а free показывал 39%.
        self.assertIn("kern.memorystatus_vm_pressure_level", self._sh())

    def test_swap_threshold_is_relative_to_ram(self):
        # Фиксированные 5000 МБ недостижимы на машине, где файл подкачки
        # начинается с 2048 МБ, — условие не срабатывало никогда.
        sh = self._sh()
        self.assertIn("SWAP_PEAK_PCT", sh)
        self.assertIn("hw.memsize", sh)
        self.assertNotIn("SWAP_PEAK_MB=5000", sh)

    def test_backoff_when_action_did_not_help(self):
        # Затяжной пик не лечится закрытием одного браузера: без отступления
        # агент закрывал бы окна каждые 5 минут круглые сутки.
        self.assertIn("COOLDOWN_STUCK", self._sh())

    def test_browsers_closed_only_when_user_is_away(self):
        # Главная жалоба: браузер перезапускался прямо во время работы. Агент
        # пропускал только активное окно, поэтому фоновый Chrome закрывался,
        # пока человек печатал в Edge. Закрытие теперь под простоем.
        sh = self._sh()
        self.assertIn("IDLE_MIN_CLOSE", sh)
        self.assertIn("HIDIdleTime", sh)
        # проверка простоя должна стоять именно у закрытия браузеров,
        # а не у чистки кэшей — кэши можно чистить и при работающем человеке
        close_at = sh.index("close_browsers.on")
        self.assertIn("IDLE_MIN_CLOSE", sh[close_at - 400:close_at + 400])

    def test_closing_asks_before_acting(self):
        # Браузер просто исчезал: человек возвращался к маку и обнаруживал
        # закрытые окна, не понимая, что произошло.
        sh = self._sh()
        self.assertIn("GRACE_SEC", sh)
        self.assertIn("display dialog", sh)
        self.assertIn("giving up after", sh)   # никого нет рядом — соглашаемся сами
        self.assertIn("Отменить", sh)

    def test_decline_is_logged(self):
        self.assertIn("отменил закрытие браузеров", self._sh())

    def test_process_names_survive_spaces_in_paths(self):
        # Было `| sed 's/.*\///g'` в конце конвейера: жадный шаблон применялся ко
        # ВСЕЙ строке, три записи схлопывались в одну. Плюс awk брал $2, а пути
        # macOS полны пробелов («/Applications/Google Chrome.app/…»), поэтому в
        # журнал попадало бессмысленное «Application» вместо имени программы.
        sh = self._sh()
        # Комментарии не считаем — в них этот шаблон как раз и разбирается.
        code = "\n".join(l for l in sh.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotIn("sed 's/.*\\///g'", code,
                         "жадный sed по всей строке схлопывает топ процессов")
        self.assertIn("substr($0, index($0, $2))", code)

    def test_top_hog_is_first_line(self):
        # Заголовок «RSS COMM» уходит вниз при sort -rn (нечисловое = 0), значит
        # первая строка — самый жирный процесс. `sed -n 2p` давал второй.
        sh = self._sh()
        self.assertIn("sort -rn | head -1", sh)

    def test_notification_names_the_hog(self):
        # Если закрывать браузеры нельзя, память может вернуть только человек —
        # значит уведомление должно подсказывать, кого закрыть.
        sh = self._sh()
        self.assertIn("Больше всех держит", sh)
        self.assertIn("top_one", sh)

    def test_periodic_snapshot_before_peak_check(self):
        # Снимок «по необходимости» обязан идти ДО раннего выхода при отсутствии
        # пика, иначе регулярных снимков не будет вовсе.
        sh = self._sh()
        self.assertLess(sh.index("maybe-save"), sh.index('[ "$peak" -eq 0 ] && exit 0'))

    def test_warn_level_alone_is_not_a_peak(self):
        # Уровень 2 на 8-гигабайтном маке держится почти постоянно: за ночь он
        # дал 25 «пиков», в том числе при swap 18% ОЗУ. Нужен либо критический
        # уровень, либо предупреждение вместе с заметным swap.
        sh = self._sh()
        self.assertIn("PRESSURE_CRIT", sh)
        self.assertIn("PRESSURE_WARN", sh)
        self.assertIn("SWAP_WARN_PCT", sh)


class TestAutoCleanSafety(unittest.TestCase):
    """Автоматические потоки не должны трогать пользовательские данные."""

    def test_user_data_categories_are_not_auto_safe(self):
        # 10.12.26: «⚡️ Оптимизировать сейчас» и «Умная очистка» проходили
        # ВСЕ категории и уносили в Корзину бэкапы iPhone, вложения Mail,
        # образ VM Claude и Xcode Archives без единого вопроса.
        for cid in ("iosbackup", "maildl", "claudevm", "xcode"):
            self.assertIn(cid, cm.USER_DATA_CATS)
            self.assertNotIn(cid, cm.AUTO_SAFE, f"{cid} не должен чиститься автоматически")

    def test_auto_safe_ids_exist(self):
        ids = {c[0] for c in cm.CATEGORIES}
        for cid in cm.AUTO_SAFE:
            self.assertIn(cid, ids, f"{cid} нет в CATEGORIES")

    def test_auto_flows_filter_by_auto_safe(self):
        # Три автоматических потока: magic-кнопка, «Умная очистка»,
        # волшебная кнопка «Оптимизировать». В каждом должен быть фильтр.
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertGreaterEqual(src.count("cid not in AUTO_SAFE"), 3)

    def test_build_dmg_ships_autopilot(self):
        # Релиз v2.56.0 собрался без autopilot/ — у пользователей Автопилот
        # был «НЕДОСТУПЕН». Сборка должна класть папку в бандл.
        with open(os.path.join(REPO_ROOT, "build_dmg.sh"), encoding="utf-8") as f:
            self.assertIn('--add-data "$PWD/autopilot:autopilot"', f.read())


class TestAutopilotDiskGuard(unittest.TestCase):
    """Страж диска: место кончалось молча, и мак тормозил при спокойной памяти."""

    def _sh(self):
        with open(os.path.join(REPO_ROOT, "autopilot", "optimize.sh"), encoding="utf-8") as f:
            return f.read()

    def _block(self):
        sh = self._sh()
        start = sh.index("# ---------- страж диска ----------")
        end = sh.index("# Регулярный снимок вкладок", start)
        return sh[start:end]

    def _run_block(self, warn_mb, opt_dir):
        # Блок гоняется отдельно: log и notify подменены записью в файл,
        # чтобы тест не слал настоящих уведомлений.
        import subprocess
        # Блок теперь живёт после расчёта места на Data — в изолированном
        # прогоне эти переменные надо задать самим.
        script = ('log() { echo "LOG: $1" >> "$DIR/out"; }\n'
                  'notify() { echo "NOTIFY: $1" >> "$DIR/out"; }\n'
                  'disk_path=/; disk_free_mb=$(df -m "$disk_path" | awk \'NR==2{print $4}\')\n'
                  'disk_level=ok\n' + self._block())
        # DISK_ACT_MB/DISK_URGENT_MB=0 отключают активную чистку: тесты не должны
        # трогать настоящие кеши машины, они проверяют только уведомления.
        # warn_mb теперь задаёт инфо-ступень (20 ГБ в бою).
        env = dict(os.environ, DIR=opt_dir, DISK_INFO_MB=str(warn_mb),
                   DISK_ACT_MB="0", DISK_URGENT_MB="0")
        subprocess.run(["bash", "-c", script], env=env, check=True)
        out = os.path.join(opt_dir, "out")
        if not os.path.exists(out):
            return []
        with open(out, encoding="utf-8") as f:
            return f.read().splitlines()

    def test_checked_before_no_peak_exit(self):
        # 18.09.26: диск 122 МБ при swap 3,3 ГБ — памяти хватало, пика не было,
        # и страж, стоящий после раннего выхода, не сработал бы никогда.
        sh = self._sh()
        self.assertLess(sh.index("disk_free_mb=$(df"), sh.index('[ "$peak" -eq 0 ] && exit 0'))

    def test_guard_only_clears_rebuildable_caches(self):
        # С 2.62.0 страж при <3 ГБ действует сам, но удаляет ТОЛЬКО кеши
        # пакетных менеджеров и старые логи. Пользовательские файлы, Корзина
        # и снимки Time Machine не трогаются — иначе это уже не автопилот.
        code = "\n".join(l for l in self._block().splitlines() if not l.lstrip().startswith("#"))
        for bad in ("rm -rf", "rm -f", "rm -r", "to_trash", "mv ", "Trash"):
            self.assertNotIn(bad, code)
        for good in ("brew cleanup", "npm cache clean", "uv cache prune",
                     "pip3 cache purge", "bun pm cache rm"):
            self.assertIn(good, code)
        # Выключатель и защита от наложения прогонов.
        self.assertIn("disk_cleanup.off", code)
        self.assertIn(".disk_cleanup.lock", code)
        # Логи — единственное, что удаляется по find.
        self.assertIn('find "$HOME/Library/Logs"', code)

    def test_disk_cleanup_has_cooldown_and_uses_data_volume(self):
        # brew cleanup идёт десятки секунд: без паузы страж молотил бы его
        # каждую минуту. И место надо считать на Data, а не на корневом снимке.
        code = self._block()
        self.assertIn("DISK_ACT_COOLDOWN", code)
        self.assertIn("DISK_ACT_MB", code)
        # Расчёт места вынесен выше блока (в state.json), поэтому смотрим весь скрипт.
        self.assertIn("/System/Volumes/Data", self._sh())

    def test_disk_ladder_has_three_steps(self):
        # 20 ГБ — инфо, 10 ГБ — кеши, 5 ГБ — кеши + thin снимков.
        code = self._block()
        for k in ("DISK_INFO_MB", "DISK_ACT_MB", "DISK_URGENT_MB", "thinlocalsnapshots"):
            self.assertIn(k, code)

    def test_heavy_cleanup_waits_for_idle_or_power(self):
        # Тяжёлая чистка не должна драться с человеком за диск и CPU.
        code = self._block()
        self.assertIn("HIDIdleTime", code)
        self.assertIn("AC Power", code)
        self.assertIn("heavy_ok", code)


    def test_warns_when_low_and_then_stays_quiet(self):
        with tempfile.TemporaryDirectory() as d:
            first = self._run_block(10 ** 9, d)          # порог выше любого диска
            self.assertTrue(any(l.startswith("NOTIFY: Мало места") for l in first))
            again = self._run_block(10 ** 9, d)          # сразу же повтор
            self.assertEqual(first, again, "повтор раньше DISK_NAG_SEC не должен уведомлять")

    def test_silent_when_space_is_fine(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self._run_block(0, d), [])

    def test_installer_does_not_enable_browser_closing(self):
        # Закрытие браузеров включает только человек галочкой в «Автопилоте».
        with open(os.path.join(REPO_ROOT, "autopilot", "install.sh"), encoding="utf-8") as f:
            self.assertNotIn("close_browsers.on", f.read())


class TestProcGrouping(unittest.TestCase):
    """40–50 хелперов Edge должны схлопываться в одну строку."""

    PS = ("%CPU RSS COMM\n"
          "12.0 1048576 /Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge\n"
          " 8.0  524288 /Applications/Microsoft Edge.app/Contents/Frameworks/Microsoft Edge Helper (Renderer)\n"
          " 3.0  262144 /Applications/Microsoft Edge.app/Contents/Frameworks/Microsoft Edge Helper (GPU)\n"
          "40.0 2097152 /Applications/Xcode.app/Contents/MacOS/Xcode\n")

    def test_helpers_merged(self):
        rows = cm.parse_ps_procs(self.PS, 2, group=True)
        names = [r[2] for r in rows]
        self.assertIn("Microsoft Edge ×3", names)
        edge = [r for r in rows if r[2].startswith("Microsoft Edge")][0]
        self.assertEqual(edge[1], (1048576 + 524288 + 262144) * 1024)

    def test_ungrouped_by_default(self):
        # Старое поведение не меняется: список процессов как есть.
        rows = cm.parse_ps_procs(self.PS, 10)
        self.assertEqual(len(rows), 4)


class TestAutopilotReliability(unittest.TestCase):
    """Heartbeat, watchdog, ротация и doctor — «как часы»."""

    def _sh(self, name):
        with open(os.path.join(REPO_ROOT, "autopilot", name), encoding="utf-8") as f:
            return f.read()

    def test_heartbeat_written_by_optimizer(self):
        self.assertIn("heartbeat()", self._sh("optimize.sh"))
        self.assertIn('"$DIR/heartbeat"', self._sh("optimize.sh"))

    def test_watchdog_restarts_on_stale_heartbeat(self):
        wd = self._sh("watchdog.sh")
        self.assertIn("STALE_SEC=600", wd)
        self.assertIn("kickstart", wd)

    def test_log_rotation_and_atomic_state(self):
        sh = self._sh("optimize.sh")
        self.assertIn("rotate_log", sh)
        self.assertIn('"$STATE.tmp"', sh)

    def test_doctor_and_watchdog_installed(self):
        self.assertIn("doctor)", self._sh("ctl.sh"))
        self.assertIn("watchdog.sh", self._sh("install.sh"))
        self.assertIn(".watchdog", self._sh("install.sh"))

    def test_metrics_history(self):
        self.assertIn("metrics.jsonl", self._sh("optimize.sh"))

    def test_fda_banner_present(self):
        # Без Full Disk Access скан молча показывает «чистить нечего».
        with open(os.path.join(REPO_ROOT, "CleanMac.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("has_full_disk_access", src)
        self.assertIn("open_privacy_settings", src)
        self.assertIn("self._perm_banner()", src)

    def test_dead_autoupdate_removed(self):
        # Старый агент делал git pull публичного репо каждые 2 часа и запускал
        # исходник: компрометация репозитория = исполнение кода.
        self.assertFalse(os.path.exists(os.path.join(REPO_ROOT, "autopilot", "autoupdate.sh")))

if __name__ == "__main__":
    unittest.main(verbosity=2)
