BUILD := build

all: $(BUILD) myexp

$(BUILD): 
	mkdir build

build/logger.o: logger.cpp logger.h CS149intrin.h CS149intrin.cpp
	g++ -c logger.cpp -o $@

build/CS149intrin.o: CS149intrin.cpp CS149intrin.h logger.cpp logger.h
	g++ -c CS149intrin.cpp -o $@

myexp: build/CS149intrin.o build/logger.o main.cpp
	g++ -I../common build/logger.o build/CS149intrin.o main.cpp -o $@

clean:
	rm -fr $(BUILD) myexp
