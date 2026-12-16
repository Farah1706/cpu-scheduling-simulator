import pygame
import sys
import copy
from os_cpu_scheduling import Engine, DATASET_A, DATASET_B, pid_key
pygame.init()
WIDTH, HEIGHT = 1280, 730
screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.RESIZABLE)
pygame.display.set_caption("CPU Scheduling Visualizer - CIT 301")

WHITE=(255,255,255); BLACK=(0,0,0); GRAY=(200,200,200); LIGHT_GRAY=(240,240,240)
DARK_GRAY=(100,100,100); BLUE=(52,152,219); GREEN=(46,204,113); RED=(231,76,60)
YELLOW=(241,196,15); PURPLE=(155,89,182); ORANGE=(230,126,34); CYAN=(26,188,156)

# Compact layout
TOP_MARGIN = 46
BUTTON_ROW_OFFSET = 54
CPU_ROW_HEIGHT = 100
GANTT_HEIGHT = 86
PRIO_WIDTH = 360
PRIO_HEIGHT = 170
TABLE_HEIGHT = 220
BUTTON_HEIGHT = 42

def make_fonts():
    base = max(12, min(22, screen.get_width()//70))
    return (
        pygame.font.Font(None, base*3),        # LARGE
        pygame.font.Font(None, int(base*1.45)),# MEDIUM
        pygame.font.Font(None, int(base*1.05)),# SMALL
        pygame.font.Font(None, base)           # TINY
    )

FONT_LARGE, FONT_MEDIUM, FONT_SMALL, FONT_TINY = make_fonts()

PROCESS_COLORS = [
    (52, 152, 219),
    (46, 204, 113),
    (155, 89, 182),
    (230, 126, 34),
    (231, 76, 60),
    (26, 188, 156),
    (241, 196, 15),
]

class Button:
    def __init__(self, x, y, w, h, text, color, text_color=WHITE, font=None):
        self.rect = pygame.Rect(x,y,w,h)
        self.text = text
        self.color = color
        self.text_color = text_color
        self.hover = False
        self.font = font  # OPTIONAL: custom font for this button
    def draw(self,surf):
        c = tuple(min(v+20,255) for v in self.color) if self.hover else self.color
        pygame.draw.rect(surf, c, self.rect, border_radius=8)
        pygame.draw.rect(surf, BLACK, self.rect,2,border_radius=8)
        f = self.font if self.font else FONT_SMALL
        t = f.render(self.text, True, self.text_color)
        surf.blit(t, t.get_rect(center=self.rect.center))
    def is_clicked(self,pos): return self.rect.collidepoint(pos)
    def update_hover(self,pos): self.hover = self.is_clicked(pos)

def color_for(pid: str):
    try: idx = int(pid[1:])
    except: idx = 0
    return PROCESS_COLORS[idx % len(PROCESS_COLORS)]

class VisualSim:
    def __init__(self):
        self.state = "MENU"
        self.clock = pygame.time.Clock()
        self.running = True
        self.selected_algo = None
        self.dataset = None
        self.animation_speed = 320  # ms per tick
        self.last_tick_ms = 0
        self.paused = False

        self.engine = None  # Engine
        self.history = []   # snapshots for back-step

        self.create_buttons()

    def create_buttons(self):
        w,h = screen.get_width(), screen.get_height()

        # Bigger font for menu buttons
        menu_btn_font = pygame.font.Font(None, 30)

        # MENU (bigger, wider)
        mbw, mbh = 460, 64
        self.menu_buttons = [
            Button(w//2-mbw//2, TOP_MARGIN+150, mbw, mbh, "A1: Fixed Priority", BLUE, font=menu_btn_font),
            Button(w//2-mbw//2, TOP_MARGIN+222, mbw, mbh, "A2: Dynamic Priority", GREEN, font=menu_btn_font),
            Button(w//2-mbw//2, TOP_MARGIN+294, mbw, mbh, "A3: Multilevel Queue", PURPLE, font=menu_btn_font),
            Button(w//2-140, TOP_MARGIN+370, 280, 56, "Exit", RED, font=menu_btn_font),
        ]

        # DATASET (leave moderate size for fit)
        self.ds_buttons = [
            Button(w//2-320, TOP_MARGIN+350, 280, 56, "Use Dataset A", BLUE, font=menu_btn_font),
            Button(w//2+40,  TOP_MARGIN+350, 280, 56, "Use Dataset B", GREEN, font=menu_btn_font),
            Button(w//2-140, TOP_MARGIN+420, 280, 56, "Back", GRAY, font=menu_btn_font),
        ]

        # CONTROLS (raised)
        y = h - BUTTON_ROW_OFFSET
        self.ctrl_buttons = [
            Button(40, y, 130, BUTTON_HEIGHT, "Play/Pause", GREEN),
            Button(180, y, 120, BUTTON_HEIGHT, "Step -->", YELLOW, BLACK),
            Button(305, y, 120, BUTTON_HEIGHT, "Step <--", YELLOW, BLACK),
            Button(430, y, 120, BUTTON_HEIGHT, "Speed +", BLUE),
            Button(555, y, 120, BUTTON_HEIGHT, "Speed -", BLUE),
            Button(680, y, 120, BUTTON_HEIGHT, "Reset", RED),
            Button(805, y, 120, BUTTON_HEIGHT, "Back", GRAY),
        ]

    def layout(self):
        w,h = screen.get_width(), screen.get_height()
        cpu_rect = pygame.Rect(40, TOP_MARGIN+32, 300, CPU_ROW_HEIGHT)
        ready_rect = pygame.Rect(cpu_rect.right+24, TOP_MARGIN+32, 520, CPU_ROW_HEIGHT)
        wait_rect  = pygame.Rect(ready_rect.right+24, TOP_MARGIN+32, w - (ready_rect.right+64), CPU_ROW_HEIGHT)
        gantt_rect = pygame.Rect(40, cpu_rect.bottom + 16, w-80, GANTT_HEIGHT)

        spacing = 14
        table_width = w - 40 - PRIO_WIDTH - spacing - 40
        table_rect = pygame.Rect(40, gantt_rect.bottom + 14, table_width, TABLE_HEIGHT)
        prio_rect  = pygame.Rect(table_rect.right + spacing, table_rect.y, PRIO_WIDTH, PRIO_HEIGHT)

        y = h - BUTTON_ROW_OFFSET
        for i,b in enumerate(self.ctrl_buttons):
            b.rect.y = y
            b.rect.x = 40 + i*135
        return cpu_rect, ready_rect, wait_rect, gantt_rect, prio_rect, table_rect

    def draw_text(self, text, font, color, x, y, center=False):
        s = font.render(text, True, color)
        r = s.get_rect(center=(x,y)) if center else s.get_rect(topleft=(x,y))
        screen.blit(s,r)

    def draw_menu(self):
        screen.fill(WHITE)
        self.draw_text("CPU SCHEDULING VISUALIZER", FONT_LARGE, BLUE, screen.get_width()//2, 28, center=True)
        self.draw_text("Select Algorithm", FONT_MEDIUM, DARK_GRAY, screen.get_width()//2, 56, center=True)
        for b in self.menu_buttons: b.draw(screen)

    def draw_dataset(self):
        screen.fill(WHITE)
        self.draw_text("SELECT DATASET", FONT_LARGE, BLUE, screen.get_width()//2, 28, center=True)

        card_w, card_h = 360, 220
        a_rect = pygame.Rect(screen.get_width()//2 - card_w - 40, TOP_MARGIN+70, card_w, card_h)
        b_rect = pygame.Rect(screen.get_width()//2 + 40, TOP_MARGIN+70, card_w, card_h)
        pygame.draw.rect(screen, LIGHT_GRAY, a_rect, border_radius=10)
        pygame.draw.rect(screen, LIGHT_GRAY, b_rect, border_radius=10)
        self.draw_text("Dataset A", FONT_MEDIUM, BLACK, a_rect.centerx, a_rect.y+18, center=True)
        self.draw_text("Dataset B", FONT_MEDIUM, BLACK, b_rect.centerx, b_rect.y+18, center=True)
        # center each button under its dataset card
        y_btn = a_rect.bottom + 18
        self.ds_buttons[0].rect.topleft = (
            a_rect.x + (a_rect.width - self.ds_buttons[0].rect.width) // 2, y_btn
        )
        self.ds_buttons[1].rect.topleft = (
            b_rect.x + (b_rect.width - self.ds_buttons[1].rect.width) // 2, y_btn
        )

        # Back centered below
        self.ds_buttons[2].rect.centerx = screen.get_width() // 2
        self.ds_buttons[2].rect.y = y_btn + 66

        y=a_rect.y+46
        for p in DATASET_A:
            self.draw_text(f"{p['pid']}: A={p['arrival']} B={p['burst']} P={p['priority']}", FONT_TINY, DARK_GRAY, a_rect.x+10, y); y+=20
        y=b_rect.y+46
        for p in DATASET_B:
            self.draw_text(f"{p['pid']}: A={p['arrival']} B={p['burst']} P={p['priority']}", FONT_TINY, DARK_GRAY, b_rect.x+10, y); y+=20

        for b in self.ds_buttons: b.draw(screen)

    def start_sim(self):
        ds = DATASET_A if self.dataset == "A" else DATASET_B
        self.engine = Engine(ds)
        self.paused = False
        self.last_tick_ms = pygame.time.get_ticks()
        self.history = [copy.deepcopy(self.engine)]

    def draw_cpu_box(self, rect):
        pygame.draw.rect(screen, LIGHT_GRAY, rect, border_radius=10)
        pygame.draw.rect(screen, BLACK, rect, 2, border_radius=10)
        self.draw_text("CPU", FONT_MEDIUM, BLACK, rect.centerx, rect.y+16, center=True)
        if self.engine.running:
            p = self.engine.running
            box = pygame.Rect(rect.x+44, rect.y+46, rect.width-88, 44)
            pygame.draw.rect(screen, color_for(p.pid), box, border_radius=6)
            pygame.draw.rect(screen, BLACK, box, 2, border_radius=6)
            meta = f"P:{getattr(p,'current_priority',p.priority)}, R:{p.remaining}"
            self.draw_text(f"{p.pid} ({meta})", FONT_SMALL, WHITE, box.centerx, box.centery, center=True)
        else:
            self.draw_text("IDLE", FONT_SMALL, GRAY, rect.centerx, rect.y+62, center=True)

    def draw_ready_wait(self, rrect, wrect):
        pygame.draw.rect(screen, LIGHT_GRAY, rrect, border_radius=10)
        pygame.draw.rect(screen, BLACK, rrect, 2, border_radius=10)
        self.draw_text("Ready Queue", FONT_MEDIUM, BLACK, rrect.x+10, rrect.y+8)
        ready = [p for p in self.engine.procs if p.arrival <= self.engine.time and p.remaining>0]
        if self.selected_algo=="A1":
            ready.sort(key=lambda p:(p.priority,p.arrival,pid_key(p.pid)))
        elif self.selected_algo=="A2":
            ready.sort(key=lambda p:(p.current_priority,p.arrival,pid_key(p.pid)))
        else:
            ready.sort(key=lambda p:(0 if p.original_burst<=6 else 1, p.arrival, pid_key(p.pid)))
        sx = rrect.x+12; sy = rrect.y+46; spacing = 86
        for i,p in enumerate(ready[:6]):
            box = pygame.Rect(sx+i*spacing, sy, 78, 42)
            pygame.draw.rect(screen, color_for(p.pid), box, border_radius=5)
            pygame.draw.rect(screen, BLACK, box, 2, border_radius=5)
            tag = f"P:{getattr(p,'current_priority',p.priority)}" if self.selected_algo!="A3" else f"Q:{1 if p.original_burst<=6 else 2}"
            self.draw_text(p.pid, FONT_TINY, WHITE, box.centerx, box.y+14, center=True)
            self.draw_text(tag, FONT_TINY, WHITE, box.centerx, box.y+30, center=True)

        pygame.draw.rect(screen, LIGHT_GRAY, wrect, border_radius=10)
        pygame.draw.rect(screen, BLACK, wrect, 2, border_radius=10)
        self.draw_text("Waiting", FONT_MEDIUM, BLACK, wrect.x+10, wrect.y+8)
        waiting = [p for p in self.engine.procs if p.arrival > self.engine.time and p.remaining>0]
        sx = wrect.x+12; sy = wrect.y+46; spacing = 68
        for i,p in enumerate(waiting[:4]):
            box = pygame.Rect(sx+i*spacing, sy, 58, 42)
            pygame.draw.rect(screen, color_for(p.pid), box, border_radius=5)
            pygame.draw.rect(screen, BLACK, box, 2, border_radius=5)
            self.draw_text(p.pid, FONT_TINY, WHITE, box.centerx, box.y+14, center=True)
            self.draw_text(f"@{p.arrival}", FONT_TINY, WHITE, box.centerx, box.y+30, center=True)

    def draw_gantt(self, rect):
        pygame.draw.rect(screen, LIGHT_GRAY, rect, border_radius=10)
        pygame.draw.rect(screen, BLACK, rect, 2, border_radius=10)
        self.draw_text("Gantt Chart", FONT_MEDIUM, BLACK, rect.x+10, rect.y+8)
        sx = rect.x+14; sy = rect.y+42; maxw = rect.width-28
        if self.engine.gantt:
            max_time = max(s.end for s in self.engine.gantt)
            scale = maxw / max(1,max_time)
            for s in self.engine.gantt[-30:]:
                ex = sx + s.start*scale
                ew = (s.end - s.start)*scale
                col = color_for(s.pid) if s.pid!="IDLE" else GRAY
                bar = pygame.Rect(ex, sy, ew, 24)
                pygame.draw.rect(screen, col, bar, border_radius=3)
                pygame.draw.rect(screen, BLACK, bar, 1, border_radius=3)
                if ew > 24 and s.pid!="IDLE":
                    self.draw_text(s.pid, FONT_TINY, WHITE, bar.centerx, bar.centery, center=True)

    def draw_priority_panel(self, rect):
        if self.selected_algo!="A2": return
        pygame.draw.rect(screen, (255,255,220), rect, border_radius=10)
        pygame.draw.rect(screen, BLACK, rect, 2, border_radius=10)
        self.draw_text("Priority Changes", FONT_SMALL, BLACK, rect.x+10, rect.y+8)
        y = rect.y+36
        for i,(pid, changes) in enumerate(list(self.engine.timeline.items())[:6]):
            tail = " --> ".join([f"Pr{p}" for t,p in changes[-5:]])
            self.draw_text(f"{pid}: {tail}", FONT_TINY, DARK_GRAY, rect.x+10, y); y += 22

    def draw_table(self, rect):
        pygame.draw.rect(screen, LIGHT_GRAY, rect, border_radius=10)
        pygame.draw.rect(screen, BLACK, rect, 2, border_radius=10)
        self.draw_text("Process Statistics (live)", FONT_MEDIUM, BLACK, rect.x+10, rect.y+8)
        headers = ["PID","Arr","Burst","Pri/CPri","Remain","Wait","Resp","Status"]
        cw = (rect.width-20)//8
        hy = rect.y+36
        for i,hdr in enumerate(headers):
            self.draw_text(hdr, FONT_SMALL, BLACK, rect.x+10+i*cw, hy)
        row_y = hy+22
        for p in sorted(self.engine.procs, key=lambda p: pid_key(p.pid)):
            status = "Done" if p.remaining==0 else ("Running" if self.engine.running and self.engine.running.pid==p.pid else ("Ready" if p.arrival<=self.engine.time else "Waiting"))
            color = GREEN if status=="Done" else (BLUE if status=="Running" else ORANGE if status=="Ready" else GRAY)
            pri = getattr(p,"current_priority",p.priority)
            data = [p.pid, str(p.arrival), str(p.burst), str(pri), str(p.remaining), str(p.waiting), str(p.response if p.response!=-1 else "N/A"), status]
            for j,val in enumerate(data):
                self.draw_text(val, FONT_TINY, color if j==7 else BLACK, rect.x+10+j*cw, row_y)
            row_y += 20

    def draw_fixed_header(self):
        self.draw_text(f"Time: {self.engine.time}", FONT_MEDIUM, BLACK, 16, 18)
        self.draw_text(f"Completed: {self.engine.completed}/{len(self.engine.procs)}", FONT_SMALL, DARK_GRAY, 16, 40)
        x = screen.get_width()-170
        if self.paused:
            self.draw_text("|| PAUSED", FONT_MEDIUM, RED, x, 18)
        if self.engine.completed == len(self.engine.procs):
            self.draw_text(" Done :) ", FONT_MEDIUM, GREEN, x, 40)

    def draw_sim(self):
        screen.fill(WHITE)
        cpu_rect, ready_rect, wait_rect, gantt_rect, prio_rect, table_rect = self.layout()

        ALGO_NAME = {"A1":"A1: Preemptive Fixed Priority", "A2":"A2: Dynamic Priority (Aging+Decay)", "A3":"A3: Two-Queue Multilevel (80/20)"}
        self.draw_text(ALGO_NAME[self.selected_algo], FONT_LARGE, BLUE, screen.get_width()//2, 24, center=True)
        self.draw_fixed_header()
        self.draw_cpu_box(cpu_rect)
        self.draw_ready_wait(ready_rect, wait_rect)
        self.draw_gantt(gantt_rect)
        self.draw_table(table_rect)
        self.draw_priority_panel(prio_rect)
        for b in self.ctrl_buttons: b.draw(screen)

    def simulate_step_forward(self):
        if self.engine.completed == len(self.engine.procs):
            self.paused = True; return
        if self.selected_algo=="A1": self.engine.step_A1()
        elif self.selected_algo=="A2": self.engine.step_A2()
        else:
            # Use the engine's authoritative A3 single-step (keeps logic in one place)
            self.engine.step_A3()
        self.history.append(copy.deepcopy(self.engine))

    def simulate_step_back(self):
        if len(self.history) <= 1: return
        self.history.pop()
        self.engine = copy.deepcopy(self.history[-1])
        self.paused = True

    def run(self):
        global FONT_LARGE, FONT_MEDIUM, FONT_SMALL, FONT_TINY
        while self.running:
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    self.running = False
                elif e.type == pygame.VIDEORESIZE:
                    screen.blit(pygame.Surface((e.w,e.h)),(0,0))
                    pygame.display.set_mode((e.w, e.h), pygame.RESIZABLE)
                    FONT_LARGE, FONT_MEDIUM, FONT_SMALL, FONT_TINY = make_fonts()
                    self.create_buttons()
                elif e.type == pygame.MOUSEMOTION:
                    pos = e.pos
                    if self.state=="MENU":
                        for b in self.menu_buttons: b.update_hover(pos)
                    elif self.state=="DATASET":
                        for b in self.ds_buttons: b.update_hover(pos)
                    elif self.state=="RUN":
                        for b in self.ctrl_buttons: b.update_hover(pos)
                elif e.type == pygame.MOUSEBUTTONDOWN:
                    pos = e.pos
                    if self.state=="MENU":
                        for i,b in enumerate(self.menu_buttons):
                            if b.is_clicked(pos):
                                if i<=2:
                                    self.selected_algo = ["A1","A2","A3"][i]
                                    self.state="DATASET"
                                else:
                                    self.running=False
                    elif self.state=="DATASET":
                        if self.ds_buttons[0].is_clicked(pos):
                            self.dataset="A"; self.start_sim(); self.state="RUN"
                        elif self.ds_buttons[1].is_clicked(pos):
                            self.dataset="B"; self.start_sim(); self.state="RUN"
                        elif self.ds_buttons[2].is_clicked(pos):
                            self.state="MENU"
                    elif self.state=="RUN":
                        for i,b in enumerate(self.ctrl_buttons):
                            if b.is_clicked(pos):
                                if i==0: self.paused = not self.paused
                                elif i==1: self.paused=True; self.simulate_step_forward()
                                elif i==2: self.paused=True; self.simulate_step_back()
                                elif i==3: self.animation_speed = max(80, self.animation_speed-80)
                                elif i==4: self.animation_speed = min(2000, self.animation_speed+80)
                                elif i==5: self.start_sim()
                                elif i==6: self.state="MENU"
                elif e.type == pygame.KEYDOWN and self.state=="RUN":
                    if e.key == pygame.K_SPACE: self.paused = not self.paused
                    elif e.key == pygame.K_RIGHT: self.simulate_step_forward()
                    elif e.key == pygame.K_LEFT: self.simulate_step_back()
                    elif e.key == pygame.K_r: self.start_sim()
                    elif e.key == pygame.K_ESCAPE: self.state="MENU"

            if self.state=="RUN" and not self.paused:
                now = pygame.time.get_ticks()
                if now - self.last_tick_ms >= self.animation_speed:
                    self.simulate_step_forward()
                    self.last_tick_ms = now

            if self.state=="MENU": self.draw_menu()
            elif self.state=="DATASET": self.draw_dataset()
            elif self.state=="RUN": self.draw_sim()

            pygame.display.flip()
            self.clock.tick(60)

        pygame.quit()
        sys.exit()

def main():
    VisualSim().run()

if __name__=="__main__":
    main()
