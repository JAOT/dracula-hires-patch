#!/usr/bin/env python3
"""Editor de saves do Vlad Tepes Dracula (ComputerHouse, 1997).

Uso:
  python dracula_save_editor.py                 -> abre a janela (escolhe o ficheiro)
  python dracula_save_editor.py Save1.0         -> abre a janela com esse save
  python dracula_save_editor.py Save1.0 --info  -> mostra o conteudo do save
  python dracula_save_editor.py Save1.0 --gold 5000 --wood 900 --food 900 --people 200

Antes de gravar, o original e copiado para <nome>.bak (so na primeira vez).
So precisa de Python 3 (o tkinter ja vem com o Python para Windows).
"""
import argparse
import gzip
import os
import shutil
import struct
import sys

COUNTIES = ['Braila', 'Brasov', 'Cuerta', 'Fagaras', 'Giurgiu', 'Hirsova',
            'Pitesti', 'Rasova', 'Sibiu', 'Snagov', 'Tirgoviste', 'Ostrov']

# Header offsets (decompressed file); layout follows the game's load routine.
EDITABLE = [  # key, label, offset, min, max
    ('gold',   'Ouro',      36, 0, 999999),
    ('wood',   'Madeira',   44, 0, 999999),
    ('food',   'Comida',    52, 0, 999999),
    ('people', 'Populacao', 60, 0, 999999),
    ('steel',  'Tecnologia STRONGERSTEEL (1-5)', 0, 1, 5),
    ('bricks', 'Tecnologia BETTERBRICKS (1-4)', 4, 1, 4),
]
READONLY = [
    ('year', 'Ano', 8), ('week', 'Semana', 12),
    ('gold_inc', 'Ouro / semana', 40), ('wood_inc', 'Madeira / semana', 48),
    ('food_inc', 'Comida / semana', 56), ('people_inc', 'Populacao / semana', 64),
    ('army', 'Exercito', 68),
]
OFF_UNITS_TOTAL = 124    # 12 x int: units per county (all sides)
OFF_UNITS_PLAYER = 172   # 12 x int: your units per county
OFF_BUILDINGS = 268      # 12 x int: buildings per county
OFF_OWNER = 203316       # 12 x int: 0 = yours
OFF_INCOME = {'gold': 204276, 'wood': 204324, 'food': 204372, 'people': 204420}
HEADER_SIZE = 205708
UNIT_SIZE, BUILDING_SIZE, COUNTY_TAIL, BATTLE_SIZE = 400, 10192, 12, 164


class SaveError(Exception):
    pass


class DraculaSave:
    def __init__(self, path):
        self.path = path
        raw = open(path, 'rb').read()
        if raw[:2] != b'\x1f\x8b':
            raise SaveError('Nao parece um save do Dracula (nao esta comprimido em gzip).')
        try:
            self.data = bytearray(gzip.decompress(raw))
        except Exception as e:
            raise SaveError('Nao consegui descomprimir o save: %s' % e)
        if len(self.data) < HEADER_SIZE:
            raise SaveError('Save demasiado pequeno (%d bytes).' % len(self.data))
        units = self.arr(OFF_UNITS_TOTAL)
        blds = self.arr(OFF_BUILDINGS)
        expected = (HEADER_SIZE + sum(units) * UNIT_SIZE + sum(blds) * BUILDING_SIZE
                    + 12 * COUNTY_TAIL + BATTLE_SIZE)
        if expected != len(self.data):
            raise SaveError('A estrutura do save nao e a esperada (%d vs %d bytes); '
                            'nao vou mexer nele.' % (len(self.data), expected))

    def get(self, off):
        return struct.unpack_from('<i', self.data, off)[0]

    def set(self, off, value):
        struct.pack_into('<i', self.data, off, int(value))

    def arr(self, off, n=12):
        return list(struct.unpack_from('<%di' % n, self.data, off))

    def values(self):
        v = {k: self.get(o) for k, _, o, _, _ in EDITABLE}
        v.update({k: self.get(o) for k, _, o in READONLY})
        return v

    def counties(self):
        own, tot, pl, bl = (self.arr(OFF_OWNER), self.arr(OFF_UNITS_TOTAL),
                            self.arr(OFF_UNITS_PLAYER), self.arr(OFF_BUILDINGS))
        inc = {k: self.arr(o) for k, o in OFF_INCOME.items()}
        return [dict(name=COUNTIES[i], yours=own[i] == 0, units=pl[i],
                     enemies=tot[i] - pl[i], buildings=bl[i],
                     income=(inc['gold'][i], inc['wood'][i], inc['food'][i], inc['people'][i]))
                for i in range(12)]

    def write(self, path=None):
        path = path or self.path
        bak = path + '.bak'
        if os.path.exists(path) and not os.path.exists(bak):
            shutil.copy2(path, bak)
        with open(path, 'wb') as f:
            f.write(gzip.compress(bytes(self.data), 9))
        return bak


def print_info(s):
    v = s.values()
    print('Ficheiro: %s' % s.path)
    print('Ano %d, semana %d' % (v['year'], v['week']))
    for k, label, _, _, _ in EDITABLE:
        if k + '_inc' in v:
            print('  %-10s %7d  (%+d por semana)' % (label, v[k], v[k + '_inc']))
        else:
            print('  %s: %d' % (label, v[k]))
    print('  %-10s %7d' % ('Exercito', v['army']))
    print('\nCondados:')
    for c in s.counties():
        print('  %-11s %-6s tropas %3d  inimigos %3d  edificios %2d  producao %s'
              % (c['name'], 'teu' if c['yours'] else '-', c['units'], c['enemies'],
                 c['buildings'], '/'.join(map(str, c['income']))))


def run_gui(path=None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title('Dracula - editor de saves')
    root.resizable(False, False)
    state = {'save': None}
    entries = {}

    top = ttk.Frame(root, padding=10)
    top.grid()
    file_lbl = ttk.Label(top, text='(nenhum save aberto)')
    file_lbl.grid(row=0, column=0, columnspan=3, sticky='w')
    info_lbl = ttk.Label(top, text='')
    info_lbl.grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 8))

    for r, (k, label, _, lo, hi) in enumerate(EDITABLE, start=2):
        ttk.Label(top, text=label).grid(row=r, column=0, sticky='w')
        e = ttk.Entry(top, width=10, justify='right')
        e.grid(row=r, column=1, padx=6, pady=2)
        entries[k] = e
        inc = ttk.Label(top, text='')
        inc.grid(row=r, column=2, sticky='w')
        entries[k + '_inc'] = inc

    tree = ttk.Treeview(top, columns=('dono', 'tropas', 'inim', 'edif', 'prod'),
                        show='tree headings', height=12)
    tree.heading('#0', text='Condado')
    for c, t, w in (('dono', 'Dono', 50), ('tropas', 'Tropas', 60), ('inim', 'Inimigos', 70),
                    ('edif', 'Edificios', 70), ('prod', 'Producao O/M/C/P', 150)):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor='center')
    tree.column('#0', width=100)
    tree.grid(row=10, column=0, columnspan=3, pady=8)

    def load(p):
        try:
            s = DraculaSave(p)
        except (SaveError, OSError) as e:
            messagebox.showerror('Erro', str(e))
            return
        state['save'] = s
        v = s.values()
        file_lbl.config(text=os.path.abspath(p))
        info_lbl.config(text='Ano %d, semana %d   -   Exercito: %d' % (v['year'], v['week'], v['army']))
        for k, *_ in EDITABLE:
            entries[k].delete(0, 'end')
            entries[k].insert(0, str(v[k]))
            if k + '_inc' in v:
                entries[k + '_inc'].config(text='%+d / semana' % v[k + '_inc'])
        tree.delete(*tree.get_children())
        for c in s.counties():
            tree.insert('', 'end', text=c['name'], values=(
                'teu' if c['yours'] else '-', c['units'], c['enemies'], c['buildings'],
                '/'.join(map(str, c['income']))))

    def open_file():
        start = os.path.dirname(state['save'].path) if state['save'] else (
            'Saves' if os.path.isdir('Saves') else '.')
        p = filedialog.askopenfilename(title='Escolhe um save', initialdir=start,
                                       filetypes=[('Saves do Dracula', '*.*')])
        if p:
            load(p)

    def save_file():
        s = state['save']
        if not s:
            return
        try:
            for k, label, off, lo, hi in EDITABLE:
                val = int(entries[k].get())
                if not lo <= val <= hi:
                    raise ValueError('%s tem de estar entre %d e %d' % (label, lo, hi))
                s.set(off, val)
        except ValueError as e:
            messagebox.showerror('Valor invalido', str(e))
            return
        bak = s.write()
        messagebox.showinfo('Gravado', 'Save gravado.\nO original esta em:\n%s' % bak)
        load(s.path)

    btns = ttk.Frame(top)
    btns.grid(row=11, column=0, columnspan=3)
    ttk.Button(btns, text='Abrir...', command=open_file).grid(row=0, column=0, padx=4)
    ttk.Button(btns, text='Gravar', command=save_file).grid(row=0, column=1, padx=4)

    if path:
        root.after(50, lambda: load(path))
    else:
        root.after(50, open_file)
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description='Editor de saves do Vlad Tepes Dracula')
    ap.add_argument('save', nargs='?')
    ap.add_argument('--info', action='store_true', help='mostra o conteudo e sai')
    for k, label, *_ in EDITABLE:
        ap.add_argument('--' + k, type=int, help=label)
    ap.add_argument('-o', '--output', help='grava noutro ficheiro em vez de substituir')
    a = ap.parse_args()

    changes = {k: getattr(a, k) for k, *_ in EDITABLE if getattr(a, k) is not None}
    if not a.save or (not a.info and not changes):
        return run_gui(a.save)
    try:
        s = DraculaSave(a.save)
    except (SaveError, OSError) as e:
        sys.exit('Erro: %s' % e)
    if changes:
        for k, label, off, lo, hi in EDITABLE:
            if k in changes:
                if not lo <= changes[k] <= hi:
                    sys.exit('Erro: %s tem de estar entre %d e %d' % (label, lo, hi))
                s.set(off, changes[k])
        bak = s.write(a.output)
        print('Gravado em %s%s' % (a.output or a.save,
                                    '' if a.output else ' (original em %s)' % bak))
    print_info(s)


if __name__ == '__main__':
    main()
