CC = qcc -Vgcc_ntox86_64
CFLAGS = -Wall -O2 -Isrc
BUILD = build
all: $(BUILD)/bms-gen $(BUILD)/bms-sup
$(BUILD)/bms-gen: src/bms_gen.c src/bms.h
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -o $@ src/bms_gen.c
$(BUILD)/bms-sup: src/bms_sup.c src/bms.h
	mkdir -p $(BUILD)
	$(CC) $(CFLAGS) -o $@ src/bms_sup.c
clean:
	rm -rf $(BUILD)
