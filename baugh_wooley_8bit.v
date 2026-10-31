module baugh_wooley_8bit (
    input  signed [7:0] a,
    input  signed [7:0] b,
    output signed [15:0] product
);

    // ---------------------------------------------------------
    // Partial products
    // ---------------------------------------------------------

    wire [7:0] pp0;
    wire [7:0] pp1;
    wire [7:0] pp2;
    wire [7:0] pp3;
    wire [7:0] pp4;
    wire [7:0] pp5;
    wire [7:0] pp6;
    wire [7:0] pp7;

    assign pp0 = a[0] ? b : 8'b0;
    assign pp1 = a[1] ? b : 8'b0;
    assign pp2 = a[2] ? b : 8'b0;
    assign pp3 = a[3] ? b : 8'b0;
    assign pp4 = a[4] ? b : 8'b0;
    assign pp5 = a[5] ? b : 8'b0;
    assign pp6 = a[6] ? b : 8'b0;
    assign pp7 = a[7] ? b : 8'b0;

    // ---------------------------------------------------------
    // Signed product
    // ---------------------------------------------------------

    wire signed [15:0] row0;
    wire signed [15:0] row1;
    wire signed [15:0] row2;
    wire signed [15:0] row3;
    wire signed [15:0] row4;
    wire signed [15:0] row5;
    wire signed [15:0] row6;
    wire signed [15:0] row7;

    assign row0 = {{8{pp0[7]}}, pp0};

    assign row1 = {{7{pp1[7]}}, pp1, 1'b0};

    assign row2 = {{6{pp2[7]}}, pp2, 2'b00};

    assign row3 = {{5{pp3[7]}}, pp3, 3'b000};

    assign row4 = {{4{pp4[7]}}, pp4, 4'b0000};

    assign row5 = {{3{pp5[7]}}, pp5, 5'b00000};

    assign row6 = {{2{pp6[7]}}, pp6, 6'b000000};

    assign row7 = {{1{pp7[7]}}, pp7, 7'b0000000};

    // ---------------------------------------------------------
    // Final addition
    // ---------------------------------------------------------

    assign product =
            row0 +
            row1 +
            row2 +
            row3 +
            row4 +
            row5 +
            row6 +
            row7;

endmodule