/* The data wires of the USB-C socket of a Raspberry Pi 5.
   Maps the registers of its USB controller and nothing else, then runs small timed programs that powerbank sends:
   the pulses are 40 microseconds long, too short for Python. A program ends with a line ".", and so does its answer.

     r REG            read             w REG VALUE      write            m REG MASK VALUE   change some bits
     z 0              restart the clock                 u TIME           wait until TIME us have been added since then
     e REG MASK T S   record the changes of some bits for T us, or until a level longer than S us ends        */
#define _GNU_SOURCE
#include <fcntl.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define BASE 0x1000480000ULL
#define SIZE 0x10000

static volatile uint32_t *r;
static uint64_t hz;

static inline uint64_t now(void) { uint64_t t; __asm__ volatile("isb; mrs %0, cntvct_el0" : "=r"(t)); return t; }
static inline double us(uint64_t a, uint64_t b) { return (double)(b - a) * 1e6 / (double)hz; }
static void until(uint64_t t0, double d) { while (us(t0, now()) < d) ; }

static void run(char *p, FILE *out)
{
	uint64_t t0 = now();
	double due = 0;
	char *save, *l;

	for (l = strtok_r(p, "\n", &save); l; l = strtok_r(NULL, "\n", &save)) {
		unsigned off, a, b, c;
		double d;

		if (sscanf(l, "r %x", &off) == 1 && off < SIZE)
			fprintf(out, "%04x=%08x\n", off & ~3u, r[off / 4]);
		else if (sscanf(l, "w %x %x", &off, &a) == 2 && off < SIZE) {
			r[off / 4] = a;
			__asm__ volatile("dsb sy");
		} else if (sscanf(l, "m %x %x %x", &off, &a, &b) == 3 && off < SIZE) {
			r[off / 4] = (r[off / 4] & ~a) | b;
			__asm__ volatile("dsb sy");
		} else if (sscanf(l, "z %x", &a) == 1) {	/* restart the clock */
			t0 = now(); due = 0;
		} else if (sscanf(l, "u %lf", &d) == 1 && d <= 5e6) {	/* wait, measured from the last z */
			due += d; until(t0, due);
		} else if (sscanf(l, "e %x %x %u %u", &off, &a, &b, &c) == 4 && off < SIZE && b <= 5000000) {
			/* record changes of the masked bits for b us; c > 0 stops after a level of c us ends */
			static uint32_t v[600]; static double t[600];
			uint64_t s = now(), k = s, n; uint32_t x = r[off / 4] & a, y; int i = 0, j;
			for (;;) {
				y = r[off / 4] & a; n = now();
				if (y != x) {
					double q = us(k, n);
					v[i] = x; t[i++] = q; k = n; x = y;
					if (i >= 598 || (c && q > c && i > 1)) break;
				}
				if (us(s, n) > b) break;
			}
			v[i] = x; t[i++] = us(k, now());
			if (c) { t0 = now(); due = 0; }
			fprintf(out, "e");
			for (j = 0; j < i; j++) fprintf(out, " %x:%.0f", v[j], t[j]);
			fprintf(out, "\n");
		} else
			fprintf(out, "? %s\n", l);
	}
}

int main(void)
{
	static char text[1 << 18], line[128];
	struct sched_param sp = { .sched_priority = 80 };
	size_t n = 0, k;
	int fd = open("/dev/mem", O_RDWR | O_SYNC | O_CLOEXEC);

	if (fd < 0) { perror("/dev/mem"); return 1; }
	r = mmap(NULL, SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, BASE);
	if (r == MAP_FAILED) { perror("mmap"); return 1; }
	close(fd);
	__asm__ volatile("mrs %0, cntfrq_el0" : "=r"(hz));
	mlockall(MCL_CURRENT | MCL_FUTURE);
	sched_setscheduler(0, SCHED_FIFO, &sp);

	while (fgets(line, sizeof line, stdin)) {
		if (!strcmp(line, ".\n")) {
			text[n] = 0;
			run(text, stdout);
			puts(".");
			fflush(stdout);
			n = 0;
			continue;
		}
		k = strlen(line);
		if (n + k >= sizeof text) return 1;
		memcpy(text + n, line, k);
		n += k;
	}
	return 0;
}
