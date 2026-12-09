VPATH = ./make
RUN_DIR = $(shell pwd)

syn:
	mkdir -p $(VPATH); \
	cd WORK_1SYN; \
	genus -batch -f ../TCL/rtl2syn.tcl < /dev/null; \
	cd "$(RUN_DIR)"; \
	date > $(VPATH)/syn;

pnr: syn
	mkdir -p $(VPATH); \
	cd WORK_2PNR; \
	innovus -cpus 8 -file ../TCL/syn2gds.tcl -stylus -no_gui < /dev/null; \
	cd "$(RUN_DIR)"; \
	date > $(VPATH)/pnr;

sim_rtl:
	mkdir -p $(VPATH); \
	cd WORK_XSIM; \
	../TCL/xsim_run.tcl -rtl ; \
	cd "$(RUN_DIR)"; \

sim_syn: syn
	mkdir -p $(VPATH); \
	cd WORK_XSIM; \
	../TCL/xsim_run.tcl -syn ; \
	cd "$(RUN_DIR)"; \

sim_pnr: pnr
	mkdir -p $(VPATH); \
	cd WORK_XSIM; \
	../TCL/xsim_run.tcl -pnr ; \
	cd "$(RUN_DIR)"; \

clean :
	rm -rf $(VPATH)/*;

clean_work: clean
	rm -rf WORK_1SYN/*; \
	rm -rf WORK_2PNR/*; \
	rm -rf WORK_3VER/*; \
	rm -rf WORK_XSIM/*; \

clean_chip: clean_work
	rm -rf SYN/*; 
	rm -rf PNR/*; 
	rm -rf LOG/*;

# Pictures of the finished layout (Innovus GUI on a virtual display).
snap:
	mkdir -p LOG/img; \
	cd WORK_2PNR; \
	xvfb-run -a -s "-screen 0 1600x1200x24" innovus -stylus -file ../TCL/snap.tcl -log ../LOG/snap < /dev/null; \
	cd "$(RUN_DIR)";
