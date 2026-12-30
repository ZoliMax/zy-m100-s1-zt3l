# ZoliMax: offline tests for s1-lab3 only.
CC      ?= gcc
SAN     := -fsanitize=address,undefined
CFLAGS  := -std=gnu99 -Wall -Wextra -Werror -O1 -g $(SAN) -I../src
B       := build

CORE    := ../src/tuya_mcu.c ../src/radar.c
GLUE    := ../src/app_radar.c $(CORE)

all: unit

.PHONY: unit

$(B):
	mkdir -p $@

# pure logic, then the real app_radar.c against SDK stubs and a simulated radar MCU
unit: | $(B)
	$(CC) $(CFLAGS) -o $(B)/test_core test_core.c $(CORE)
	$(CC) $(CFLAGS) -Wno-unused-parameter -Istubs -I../src/include -o $(B)/test_glue test_glue.c $(GLUE)
	$(CC) $(CFLAGS) -Wno-unused-parameter -DRADAR_S1_ONLY -Istubs -I../src/include -o $(B)/test_s1 test_s1.c $(GLUE)
	$(CC) $(CFLAGS) -Wno-unused-parameter -DRADAR_S1_ONLY -Istubs -I../src/include -o $(B)/test_s1_2hz test_s1_2hz.c $(GLUE)
	$(CC) $(CFLAGS) -Wno-unused-parameter -DRADAR_S1_ONLY -Istubs -I../src/include -o $(B)/test_s1_resume test_s1_resume.c $(GLUE)
	$(B)/test_core
	cd $(B) && ./test_glue
	$(B)/test_s1
	$(B)/test_s1_2hz
	$(B)/test_s1_resume
