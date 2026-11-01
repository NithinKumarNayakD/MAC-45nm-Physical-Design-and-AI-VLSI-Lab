`timescale 1ns/1ps

module h_reduction_8input_tb;

    reg signed [15:0] p0;
    reg signed [15:0] p1;
    reg signed [15:0] p2;
    reg signed [15:0] p3;
    reg signed [15:0] p4;
    reg signed [15:0] p5;
    reg signed [15:0] p6;
    reg signed [15:0] p7;

    wire signed [18:0] reduction_out;

    h_reduction_8input uut (
        .p0(p0),
        .p1(p1),
        .p2(p2),
        .p3(p3),
        .p4(p4),
        .p5(p5),
        .p6(p6),
        .p7(p7),
        .reduction_out(reduction_out)
    );

    initial begin

        $monitor(
        "P0=%d P1=%d P2=%d P3=%d P4=%d P5=%d P6=%d P7=%d | Reduction=%d",
        p0,p1,p2,p3,p4,p5,p6,p7,reduction_out
        );

        // Test 1
        p0 = 10;
        p1 = 20;
        p2 = 30;
        p3 = 40;
        p4 = 50;
        p5 = 60;
        p6 = 70;
        p7 = 80;
        #10;

        // Test 2
        p0 = -10;
        p1 = 20;
        p2 = -30;
        p3 = 40;
        p4 = -50;
        p5 = 60;
        p6 = -70;
        p7 = 80;
        #10;

        // Test 3
        p0 = -100;
        p1 = -200;
        p2 = -300;
        p3 = -400;
        p4 = 100;
        p5 = 200;
        p6 = 300;
        p7 = 400;
        #10;

        // Test 4
        p0 = 127;
        p1 = 127;
        p2 = 127;
        p3 = 127;
        p4 = 127;
        p5 = 127;
        p6 = 127;
        p7 = 127;
        #10;

        $finish;

    end

endmodule